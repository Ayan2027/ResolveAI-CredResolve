"""Isolated sandbox workspaces.

Each investigation gets a private copy of the Collectly sandbox (code, config,
tests) with a freshly seeded database and log. All writes are confined to the
workspace; the sandbox source folder and anything resembling production are
never written. Tests, seed data and the compliance-owned calling policy are
read-only even inside the workspace, so the agent cannot "fix" a failure by
editing the test or a compliance rule.
"""
import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from ..config import settings

PROTECTED_PREFIXES = ("tests/", "data/", "config/calling_policy.json", "sandbox_cli.py", "pytest.ini")
WRITABLE_PREFIXES = ("collectly/",)


class SandboxError(RuntimeError):
    pass


class Workspace:
    def __init__(self, path: Path):
        self.path = Path(path).resolve()

    # ------------------------------------------------------------------ lifecycle
    @classmethod
    def create(cls, name: str) -> "Workspace":
        root = settings.workspace_root.resolve()
        root.mkdir(parents=True, exist_ok=True)
        dest = root / name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(settings.sandbox_source, dest,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.db", "app.log", ".pytest_cache"))
        ws = cls(dest)
        proc = ws._run([sys.executable, "data/seed.py"])
        if proc.returncode != 0:
            raise SandboxError(f"seeding failed: {proc.stderr[-800:]}")
        (dest / ".originals").mkdir(exist_ok=True)
        return ws

    def exists(self) -> bool:
        return self.path.exists()

    def _env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC", "DATABASE_URL", "SECRET"))}
        env["PYTHONPATH"] = str(self.path)
        env["COLLECTLY_DB"] = str(self.path / "data" / "sandbox.db")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return env

    def _run(self, cmd: list[str], timeout: int | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, cwd=self.path, env=self._env(), capture_output=True, text=True,
                              timeout=timeout or settings.tool_timeout_s)

    # ------------------------------------------------------------------ path safety
    def rel(self, path: str) -> str:
        p = (self.path / path).resolve()
        if self.path not in p.parents and p != self.path:
            raise SandboxError(f"path escapes the sandbox workspace: {path}")
        return p.relative_to(self.path).as_posix()

    def assert_writable(self, path: str) -> str:
        rel = self.rel(path)
        if rel.startswith(PROTECTED_PREFIXES) or not rel.startswith(WRITABLE_PREFIXES):
            raise SandboxError(f"'{rel}' is protected: the agent may only change application code under "
                               f"{', '.join(WRITABLE_PREFIXES)} (tests, seed data and compliance config are read-only)")
        return rel

    # ------------------------------------------------------------------ read tools
    def read_file(self, path: str, start: int = 1, end: int | None = None) -> dict:
        rel = self.rel(path)
        lines = (self.path / rel).read_text(encoding="utf-8").splitlines()
        end = min(end or len(lines), len(lines))
        return {"path": rel, "start": start, "end": end, "total_lines": len(lines),
                "content": "\n".join(f"{i:>4}  {lines[i - 1]}" for i in range(max(1, start), end + 1))}

    def search_code(self, pattern: str, glob: str = "**/*.py", max_hits: int = 40) -> dict:
        rx = re.compile(pattern, re.I)
        hits = []
        for file in sorted(self.path.glob(glob)):
            if ".originals" in file.parts or "__pycache__" in file.parts:
                continue
            for n, line in enumerate(file.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                if rx.search(line):
                    hits.append({"file": file.relative_to(self.path).as_posix(), "line": n, "text": line.strip()})
                    if len(hits) >= max_hits:
                        return {"pattern": pattern, "hits": hits, "truncated": True}
        return {"pattern": pattern, "hits": hits, "truncated": False}

    def read_logs(self, contains: list[str] | None = None, level: str | None = None,
                  date_from: str | None = None, date_to: str | None = None, limit: int = 25) -> dict:
        matched, total = [], 0
        log = self.path / "logs" / "app.log"
        for line in log.read_text(encoding="utf-8").splitlines():
            day = line[:10]
            if date_from and day < date_from:
                continue
            if date_to and day > date_to:
                continue
            if level and f" {level.upper()} " not in line:
                continue
            if contains and not all(c.lower() in line.lower() for c in contains):
                continue
            total += 1
            if len(matched) < limit:
                matched.append(line)
        return {"filters": {"contains": contains, "level": level, "from": date_from, "to": date_to},
                "total_matches": total, "lines": matched}

    def query_db(self, sql: str, params: list | None = None, max_rows: int = 200) -> dict:
        stripped = sql.strip().rstrip(";")
        if not re.match(r"^(select|with|pragma table_info)\b", stripped, re.I) or ";" in stripped:
            raise SandboxError("only single read-only SELECT queries are allowed")
        conn = sqlite3.connect(f"file:{self.path / 'data' / 'sandbox.db'}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(stripped, params or [])
            rows = [dict(r) for r in cur.fetchmany(max_rows + 1)]
        finally:
            conn.close()
        return {"sql": stripped, "params": params or [], "rows": rows[:max_rows], "truncated": len(rows) > max_rows}

    def call_api(self, path: str) -> dict:
        if not path.startswith("/"):
            raise SandboxError("API path must start with /")
        proc = self._run([sys.executable, "sandbox_cli.py", "api", path])
        if proc.returncode != 0:
            raise SandboxError(f"API call failed: {proc.stderr[-600:]}")
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        return {"path": path, **out}

    # ------------------------------------------------------------------ write tools
    def apply_change(self, path: str, new_content: str) -> dict:
        rel = self.assert_writable(path)
        target = self.path / rel
        old = target.read_text(encoding="utf-8")
        backup = self.path / ".originals" / rel.replace("/", "__")
        if not backup.exists():
            backup.write_text(old, encoding="utf-8")
        target.write_text(new_content, encoding="utf-8")
        return {"path": rel, "diff": unified_diff(rel, old, new_content)}

    def revert_all(self) -> list[str]:
        restored = []
        for backup in (self.path / ".originals").glob("*"):
            rel = backup.name.replace("__", "/")
            (self.path / rel).write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
            backup.unlink()
            restored.append(rel)
        return restored

    def current_diff(self) -> str:
        parts = []
        for backup in sorted((self.path / ".originals").glob("*")):
            rel = backup.name.replace("__", "/")
            parts.append(unified_diff(rel, backup.read_text(encoding="utf-8"),
                                      (self.path / rel).read_text(encoding="utf-8")))
        return "".join(parts)

    # ------------------------------------------------------------------ tests
    def run_tests(self, selection: list[str] | None = None) -> dict:
        report = self.path / ".pytest-report.xml"
        if report.exists():
            report.unlink()
        cmd = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", f"--junitxml={report}"]
        cmd += selection or []
        started = time.time()
        try:
            proc = self._run(cmd, timeout=settings.tool_timeout_s * 2)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "test run timed out", "tests": [], "passed": 0, "failed": 0}
        results = []
        if report.exists():
            for case in ET.parse(report).getroot().iter("testcase"):
                failure = case.find("failure")
                error = case.find("error")
                node = failure if failure is not None else error
                results.append({
                    "id": f"{case.get('classname', '').replace('.', '/')}.py::{case.get('name')}",
                    "name": case.get("name"),
                    "outcome": "passed" if node is None else ("failed" if failure is not None else "error"),
                    "message": (node.get("message") or "")[:500] if node is not None else "",
                    "details": (node.text or "")[-1500:] if node is not None else "",
                })
        passed = sum(1 for r in results if r["outcome"] == "passed")
        return {"ok": proc.returncode == 0, "exit_code": proc.returncode, "passed": passed,
                "failed": len(results) - passed, "tests": results, "duration_s": round(time.time() - started, 2),
                "output_tail": proc.stdout[-2500:]}


def unified_diff(rel: str, old: str, new: str) -> str:
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        fromfile=f"a/{rel}", tofile=f"b/{rel}"))


def reset_all_workspaces() -> int:
    root = settings.workspace_root
    if not root.exists():
        return 0
    count = 0
    for child in root.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
            count += 1
    return count
