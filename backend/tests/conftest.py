import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="resolveai-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["WORKSPACE_ROOT"] = f"{_TMP}/workspaces"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["SEED_DEMO_DATA"] = "true"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.main import app  # noqa: E402


def _reset_db():
    from app.seed import seed
    dbmod.Base.metadata.drop_all(dbmod.engine)
    dbmod.init_db()
    with dbmod.SessionLocal() as s:
        seed(s)


@pytest.fixture()
def client():
    _reset_db()
    with TestClient(app) as c:
        yield c


class Api:
    """Small helper that logs in as demo users and talks to the API."""

    def __init__(self, client: TestClient):
        self.c = client
        self.tokens = {}

    def login(self, who: str) -> dict:
        if who not in self.tokens:
            r = self.c.post("/api/auth/login", json={"email": f"{who}@resolveai.dev", "password": "demo1234"})
            assert r.status_code == 200, r.text
            self.tokens[who] = r.json()["token"]
        return {"Authorization": f"Bearer {self.tokens[who]}"}

    def get(self, who, path, **kw):
        return self.c.get(path, headers=self.login(who), **kw)

    def post(self, who, path, body=None):
        return self.c.post(path, json=body or {}, headers=self.login(who))

    def put(self, who, path, body):
        return self.c.put(path, json=body, headers=self.login(who))

    def patch(self, who, path, body):
        return self.c.patch(path, json=body, headers=self.login(who))

    def new_request(self, who, text):
        r = self.post(who, "/api/requests", {"description": text})
        assert r.status_code == 201, r.text
        return r.json()

    def say(self, who, rid, text):
        r = self.post(who, f"/api/requests/{rid}/messages", {"content": text})
        assert r.status_code == 200, r.text
        return r.json()

    def last_agent(self, req):
        return [m for m in req["messages"] if m["role"] == "assistant"][-1]


@pytest.fixture()
def api(client):
    return Api(client)
