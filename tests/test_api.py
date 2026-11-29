import os

import pytest

pytestmark = [pytest.mark.database,
              pytest.mark.skipif(not os.environ.get("AIE_TEST_DATABASE_URL"), reason="needs AIE_TEST_DATABASE_URL")]

from aie import db  # noqa: E402
from aie.db import Jsonb  # noqa: E402

TOKEN = "approve-me"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("APPROVAL_TOKEN", TOKEN)
    from fastapi.testclient import TestClient

    from aie.api import app
    with TestClient(app) as c:
        with db.connect() as conn:
            conn.execute("TRUNCATE incidents, investigations, jobs, fixes, audit CASCADE")
            conn.execute("INSERT INTO incidents (id, status) VALUES ('inc-0000', 'open')")
            conn.execute("INSERT INTO investigations (incident_id, mode) VALUES ('inc-0000', 'full')")
            c.fix = conn.execute(
                "INSERT INTO fixes (investigation_id, round, status, verify, pr_title, pr_body) SELECT id, 1, "
                "'awaiting_approval', %s, 'T', 'B' FROM investigations RETURNING id", (Jsonb({"tree": "t" * 40}),)
            ).fetchone()["id"]
        yield c


def decide(client, approve=True, name="Pat", token=TOKEN):
    headers = {"x-requested-with": "dashboard"} | ({"x-approval-token": token} if token is not None else {})
    return client.post(f"/api/fixes/{client.fix}/decision", json={"approve": approve, "name": name}, headers=headers)


def jobs():
    with db.connect() as c:
        return c.execute("SELECT kind FROM jobs").fetchall()


@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_no_approval_without_the_token(client, token):
    assert decide(client, token=token).status_code == 403 and jobs() == []


def test_a_name_is_required(client):
    assert decide(client, name=" ").status_code == 422 and jobs() == []


def test_reject_creates_nothing(client):
    assert decide(client, approve=False).json() == {"status": "rejected"} and jobs() == []
    assert decide(client).status_code == 409


def test_approve_queues_one_branch_and_is_audited(client):
    assert decide(client).json() == {"status": "approved"}
    assert decide(client).status_code == 409
    assert [j["kind"] for j in jobs()] == ["branch"]
    with db.connect() as c:
        row = c.execute("SELECT * FROM audit WHERE action = 'approve'").fetchone()
    assert row["actor"] == "person" and row["detail"]["by"] == "Pat"


def test_lab_refuses_a_branch_that_was_not_approved(client, monkeypatch):
    worker = pytest.importorskip("aie.lab.worker")
    monkeypatch.setattr(worker, "incident_row", lambda *a: {"repo": "/none", "head": "h"})
    with db.connect() as c, pytest.raises(RuntimeError, match="not approved"):
        worker.branch(c, {"request": {"incident": "inc-0000", "fix_id": client.fix}})


def test_other_websites_cannot_start_work(client):
    assert client.post("/api/incidents/inc-0000/capture").status_code == 403
    assert client.post("/api/investigations", json={"incident": "inc-0000"}).status_code == 403 and jobs() == []


def test_capture_is_refused_for_unknown_or_used_incidents(client, monkeypatch):
    from aie import api
    monkeypatch.setattr(api, "CATALOG", ["inc-0000"])
    h = {"x-requested-with": "dashboard"}
    assert client.post("/api/incidents/inc-ffff/capture", headers=h).status_code == 404
    assert client.post("/api/incidents/inc-0000/capture", headers=h).status_code == 409 and jobs() == []
