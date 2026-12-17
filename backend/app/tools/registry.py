"""Tool registry. Every tool call is executed here, timed, stored in
`tool_calls` and mirrored to the audit log. The agent never touches the
sandbox or knowledge base except through this module."""
import time
from dataclasses import dataclass

from sqlalchemy.orm import Session

from .. import audit
from ..knowledge import store
from ..llm.base import ToolSpec
from ..models import Investigation, ToolCall
from ..sandbox.workspace import SandboxError, Workspace
from ..util import truncate


@dataclass
class ToolContext:
    db: Session
    investigation: Investigation
    workspace: Workspace
    request_id: int
    sandbox_write_authorised: bool = False


class ToolDenied(RuntimeError):
    pass


def _tools(ctx: ToolContext) -> dict:
    ws = ctx.workspace
    return {
        "search_knowledge": (lambda query, kinds=None, top_k=5:
                             {"results": store.search(ctx.db, query, kinds=kinds, top_k=top_k)}, "read"),
        "discover_endpoints": (lambda: _endpoints(ws), "read"),
        "call_api": (lambda path: ws.call_api(path), "read"),
        "query_db": (lambda sql, params=None: ws.query_db(sql, params), "read"),
        "read_logs": (lambda contains=None, level=None, date_from=None, date_to=None, limit=25:
                      ws.read_logs(contains, level, date_from, date_to, limit), "read"),
        "search_code": (lambda pattern, glob="**/*.py": ws.search_code(pattern, glob), "read"),
        "read_file": (lambda path, start=1, end=None: ws.read_file(path, start, end), "read"),
        "run_tests": (lambda selection=None: ws.run_tests(selection), "read"),
        "apply_patch": (lambda path, new_content: ws.apply_change(path, new_content), "sandbox_write"),
        "revert_patches": (lambda: {"restored": ws.revert_all()}, "sandbox_write"),
    }


def _endpoints(ws: Workspace) -> dict:
    spec = ws.call_api("/openapi.json")["body"]
    out = []
    for path, ops in spec.get("paths", {}).items():
        for method, op in ops.items():
            out.append({"method": method.upper(), "path": path, "operation": op.get("operationId", ""),
                        "params": [p["name"] for p in op.get("parameters", [])]})
    return {"service": spec.get("info", {}).get("title"), "endpoints": out}


def execute(ctx: ToolContext, tool: str, purpose: str, **args) -> dict:
    registry = _tools(ctx)
    if tool not in registry:
        raise ToolDenied(f"unknown tool {tool}")
    fn, effect = registry[tool]
    if effect == "sandbox_write" and not ctx.sandbox_write_authorised:
        audit.log(ctx.db, category="security", action="tool_denied", request_id=ctx.request_id,
                  detail=f"{tool} blocked: sandbox changes not authorised by an Engineer/Admin", data={"args": list(args)})
        raise ToolDenied(f"{tool} requires explicit authorisation for sandbox code changes")
    started = time.time()
    ok, result = True, None
    try:
        result = fn(**args)
    except (SandboxError, ValueError, OSError) as exc:
        ok, result = False, {"error": str(exc)}
    except Exception as exc:  # unexpected failure is recorded, never hidden
        ok, result = False, {"error": f"{type(exc).__name__}: {exc}"}
    latency = int((time.time() - started) * 1000)
    call = ToolCall(investigation_id=ctx.investigation.id, request_id=ctx.request_id, tool=tool, purpose=purpose,
                    args=truncate(args, 3000), result=truncate(result, 8000), ok=ok, latency_ms=latency)
    ctx.db.add(call)
    ctx.db.flush()
    audit.log(ctx.db, category="tool", action=tool, request_id=ctx.request_id,
              detail=f"{purpose} ({'ok' if ok else 'failed'}, {latency} ms)", data={"tool_call_id": call.id})
    result = dict(result) if isinstance(result, dict) else {"value": result}
    result["_tool_call_id"] = call.id
    result["_ok"] = ok
    return result


READ_ONLY_SPECS = [
    ("search_knowledge", "Search historical issues, business rules, PRDs and decisions. Results carry trust flags "
                         "(outdated/draft/conflicting) that must be respected.",
     {"type": "object", "properties": {"query": {"type": "string"}, "kinds": {"type": "array", "items": {"type": "string"}}},
      "required": ["query"]}),
    ("discover_endpoints", "List the sandbox service's HTTP endpoints.", {"type": "object", "properties": {}}),
    ("call_api", "GET a sandbox API path, e.g. /api/dashboard/summary?from=2026-12-01&to=2026-12-07",
     {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}),
    ("query_db", "Run one read-only SELECT against the sandbox database.",
     {"type": "object", "properties": {"sql": {"type": "string"}, "params": {"type": "array"}}, "required": ["sql"]}),
    ("read_logs", "Filter the sandbox application log.",
     {"type": "object", "properties": {"contains": {"type": "array", "items": {"type": "string"}}, "level": {"type": "string"},
                                       "date_from": {"type": "string"}, "date_to": {"type": "string"}}}),
    ("search_code", "Regex search over sandbox source.",
     {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}),
    ("read_file", "Read a sandbox source file.",
     {"type": "object", "properties": {"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}},
      "required": ["path"]}),
]


def llm_tool_specs(ctx: ToolContext) -> list[ToolSpec]:
    """Read-only tools exposed to an LLM. Patching and tests are run by the harness, not the model."""
    specs = []
    for name, desc, schema in READ_ONLY_SPECS:
        specs.append(ToolSpec(name=name, description=desc, input_schema=schema,
                              handler=lambda _n=name, **kw: execute(ctx, _n, f"LLM requested {_n}", **kw)))
    return specs
