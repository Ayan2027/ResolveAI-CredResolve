"""Command-line entry used by ResolveAI tools to talk to a sandbox workspace.

    python sandbox_cli.py api "/api/dashboard/summary?from=2026-12-01&to=2026-12-07"
    python sandbox_cli.py seed

Runs against the code in *this* directory, so a patched workspace answers with
patched behaviour. The database is opened read-only for API calls.
"""
import json
import sys


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"error": "usage: sandbox_cli.py api <path> | seed"}))
        return 2
    cmd = argv[1]
    if cmd == "api":
        from fastapi.testclient import TestClient
        from collectly.api import app

        client = TestClient(app)
        resp = client.get(argv[2])
        print(json.dumps({"status_code": resp.status_code, "body": resp.json()}))
        return 0
    if cmd == "seed":
        from data.seed import seed
        print(json.dumps(seed()))
        return 0
    print(json.dumps({"error": f"unknown command {cmd}"}))
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
