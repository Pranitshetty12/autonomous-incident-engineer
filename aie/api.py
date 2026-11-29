"""Dashboard API. It shows state, queues work and records a person's decision. It cannot run experiments."""
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from aie import db
from aie.coordinator_modes import MODES
from aie.db import Jsonb

# Opaque ids only. What is wrong in each one is not in this image.
CATALOG = [i for i in os.environ.get("CATALOG", "").replace(",", " ").split() if i]


@asynccontextmanager
async def lifespan(app):
    db.init()
    yield


app = FastAPI(title="Autonomous Incident Engineer", lifespan=lifespan)


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Another website cannot set this header, so it cannot start work in the person's name."""
    if request.method == "POST" and request.headers.get("x-requested-with") != "dashboard":
        return JSONResponse({"detail": "missing request header"}, 403)
    return await call_next(request)


def rows(sql, *args):
    with db.connect() as c:
        return c.execute(sql, args).fetchall()


def one(sql, *args):
    found = rows(sql, *args)
    if not found:
        raise HTTPException(404, "not found")
    return found[0]


@app.get("/api/incidents")
def incidents():
    captured = {r["id"]: r for r in rows("SELECT id, status, signal, before, after, created_at FROM incidents")}
    empty = {"status": "available", "signal": None, "before": None, "after": None, "created_at": None}
    return [captured.get(i, {"id": i, **empty}) for i in dict.fromkeys([*CATALOG, *captured])]


@app.post("/api/incidents/{incident}/capture")
def capture(incident: str):
    if incident not in CATALOG:
        raise HTTPException(404, "unknown incident")
    with db.connect() as c, c.transaction():
        # A new capture would replace the repository and evidence that existing cases rely on.
        if c.execute("SELECT 1 FROM investigations WHERE incident_id = %s", (incident,)).fetchone() or c.execute(
                "SELECT 1 FROM incidents WHERE id = %s AND status = 'capturing'", (incident,)).fetchone():
            raise HTTPException(409, "already captured")
        c.execute("INSERT INTO incidents (id, status) VALUES (%s, 'capturing') ON CONFLICT (id) DO UPDATE "
                  "SET status = 'capturing'", (incident,))
        c.execute("INSERT INTO jobs (kind, request) VALUES ('capture', %s)", (Jsonb({"incident": incident}),))
        db.audit(c, "person", "capture", incident=incident)
    return {"ok": True}


class Start(BaseModel):
    incident: str
    mode: str = "full"


@app.post("/api/investigations")
def start(body: Start):
    if body.mode not in MODES:
        raise HTTPException(422, "unknown mode")
    one("SELECT id FROM incidents WHERE id = %s", body.incident)
    with db.connect() as c:
        row = c.execute("INSERT INTO investigations (incident_id, mode) VALUES (%s, %s) RETURNING id",
                        (body.incident, body.mode)).fetchone()
        db.audit(c, "person", "investigate", incident=body.incident, investigation=row["id"], mode=body.mode)
    return row


@app.get("/api/investigations")
def investigations():
    return rows("SELECT id, incident_id, mode, status, note, model, outcome->>'label' AS label, created_at, "
                "finished_at FROM investigations ORDER BY id DESC LIMIT 100")


@app.get("/api/investigations/{inv}")
def investigation(inv: int):
    main = one("SELECT * FROM investigations WHERE id = %s", inv)
    jobs = rows("SELECT id, key, kind, status, request, plan, output, error, created_at, started_at, finished_at "
                "FROM jobs WHERE investigation_id = %s ORDER BY id", inv)
    for job in jobs:
        job["runs"] = rows("SELECT condition, rep, present, value, attempts, created_at FROM runs WHERE job_id = %s "
                           "ORDER BY created_at", job["id"])
    return {
        "investigation": main, "jobs": jobs,
        "incident": one("SELECT id, signal, good, head, before, after, commits FROM incidents WHERE id = %s",
                        main["incident_id"]),
        "hypotheses": rows("SELECT * FROM hypotheses WHERE investigation_id = %s ORDER BY rank", inv),
        "fixes": rows("SELECT * FROM fixes WHERE investigation_id = %s ORDER BY round", inv),
        "steps": rows("SELECT key, started_at, finished_at FROM steps WHERE investigation_id = %s "
                      "ORDER BY started_at", inv),
        "choices": rows("SELECT key, output FROM steps WHERE investigation_id = %s AND key LIKE 'choose:%%' "
                        "AND finished_at IS NOT NULL ORDER BY started_at", inv),
        "events": rows("SELECT step, seq, payload, created_at FROM agent_events WHERE investigation_id = %s "
                       "AND kind = 'tool' ORDER BY created_at", inv),
        "audit": rows("SELECT at, actor, role, action, allowed, detail FROM audit WHERE investigation_id = %s "
                      "ORDER BY id DESC LIMIT 200", inv)}


class Decision(BaseModel):
    approve: bool
    name: str


@app.post("/api/fixes/{fix_id}/decision")
def decide(fix_id: int, body: Decision, x_approval_token: str = Header("")):
    if not hmac.compare_digest(x_approval_token.encode(), os.environ["APPROVAL_TOKEN"].encode()):
        raise HTTPException(403, "approval token required")
    name = body.name.strip()[:80]
    if not name:
        raise HTTPException(422, "a name is required")
    with db.connect() as c, c.transaction():
        fix = c.execute("UPDATE fixes SET status = %s, decided_by = %s, decided_at = now() WHERE id = %s AND "
                        "status = 'awaiting_approval' RETURNING *",
                        ("approved" if body.approve else "rejected", name, fix_id)).fetchone()
        if not fix:
            raise HTTPException(409, "this fix is not waiting for a decision")
        inv = c.execute("SELECT * FROM investigations WHERE id = %s", (fix["investigation_id"],)).fetchone()
        db.audit(c, "person", "approve" if body.approve else "reject", incident=inv["incident_id"],
                 investigation=inv["id"], fix=fix_id, by=name)
        if body.approve:
            c.execute("INSERT INTO jobs (investigation_id, key, kind, request) VALUES (%s, %s, 'branch', %s)",
                      (inv["id"], f"branch:{fix['round']}", Jsonb({
                          "incident": inv["incident_id"], "tree": fix["verify"]["tree"], "fix_id": fix_id,
                          "name": f"fix/{inv['incident_id']}-{inv['id']}", "message": fix["pr_title"][:200]})))
    return {"status": fix["status"]}


@app.get("/api/results")
def results():
    file = Path("/app/results/summary.json")
    return json.loads(file.read_text()) if file.exists() else None


if Path("/app/web").exists():
    app.mount("/", StaticFiles(directory="/app/web", html=True))
