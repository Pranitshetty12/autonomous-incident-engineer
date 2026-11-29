"""Pipeline test: real lab, MCP, telemetry and database, with a SCRIPTED model. Not an AI result.

docker compose exec -T coordinator python - < tests/e2e_scripted.py     (run again to resume after a kill)
"""
from aie import agents, coordinator, db
from aie.llm import FakeLLM

INCIDENT = "inc-81de"
GOOD_CHECK = """
async def check(client):
    r = await client.post("/api/carts/atk-1/items", json={"product_id": 30, "qty": 2})
    assert r.status_code == 200
    body = {"cart_id": "atk-1", "currency": "USD", "idempotency_key": "atk-o1", "coupon": "SAVE10"}
    r = await client.post("/api/checkout", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 2618 - 262, r.text
"""
UNFAIR = "async def check(client):\n    r = await client.get('/api/products/30')\n    assert r.status_code == 418\n"


def reply(system, contents, tools):
    turns = sum(c["role"] == "model" for c in contents)
    text = str(contents)
    if "You investigate" in system:
        if turns == 0:
            return "git_log", {}
        if turns == 1:
            return "run_sql", {"query": "SELECT phase, service, name, countIf(http_status >= 500) AS failed, count() AS n "
                                        "FROM spans GROUP BY ALL ORDER BY failed DESC LIMIT 8"}
        log = contents[2]["parts"][0]["functionResponse"]["response"]["output"]
        blocks = [b for b in log.split("\n\n") if b.strip()]
        commits = []
        for line in log.splitlines():
            if len(line) > 42 and line[40] == " ":
                commits.append([line[:40], []])
            elif line.strip() and commits:
                commits[-1][1].append(line.strip())
        assert blocks
        cause = [s for s, f in commits if "config/checkout.yaml" in f][0]
        other = [s for s, f in commits if "config/checkout.yaml" not in f and f != ["README.md"]][0]
        return "submit", {"hypotheses": [
            {"title": "Scripted wrong guess", "suspects": [other], "mechanism": "scripted", "prediction": "scripted",
             "evidence": [{"kind": "commit", "ref": other, "note": "scripted"}]},
            {"title": "Scripted right guess", "suspects": [cause], "mechanism": "scripted", "prediction": "scripted",
             "evidence": [{"kind": "commit", "ref": cause, "note": "scripted"}]}]}
    if "next experiment" in system:
        done = text.count("- screen") + text.count("- prove")
        action, which = [("screen", 1), ("screen", 2), ("prove", 2)][done]
        return "submit", {"action": action, "hypothesis_ids": [which], "reason": "scripted"}
    if "break a fix" in system:
        return "submit", {"checks": [{"name": "discounted order", "why": "scripted", "code": GOOD_CHECK},
                                     {"name": "unfair check", "why": "scripted", "code": UNFAIR}]}
    return "submit", {"summary": "Scripted fix", "pr_title": "Restore payment timeout", "pr_body": "Scripted text.",
                      "edits": [{"file": "config/checkout.yaml", "old": "payment_timeout_s: 0.02",
                                 "new": "payment_timeout_s: 2.0"}]}


with db.connect() as conn:
    inv = conn.execute("SELECT * FROM investigations WHERE model = 'fake' AND status = 'running'").fetchone()
    inv = inv or conn.execute("INSERT INTO investigations (incident_id, mode, model) VALUES (%s, 'full', 'fake') "
                              "RETURNING *", (INCIDENT,)).fetchone()
    print("investigation", inv["id"], flush=True)
    status = coordinator.process(conn, inv, FakeLLM(reply),
                                 lambda r, i, n: agents.Tools("http://mcp:8200/mcp", r, i, n))
    row = conn.execute("SELECT status, note, outcome FROM investigations WHERE id = %s", (inv["id"],)).fetchone()
    print(status, row["note"], row["outcome"], flush=True)
