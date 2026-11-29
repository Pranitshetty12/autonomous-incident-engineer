"""Lab worker: takes jobs from the database and runs them. No AI and no internet here.

It is the only process with the Docker socket. Agents cannot reach it; they can only propose typed
experiment requests, which the coordinator and this worker both validate.
"""
import hashlib
import json
import os
import time
import traceback
from pathlib import Path

from aie import db, judge
from aie.db import Jsonb
from aie.lab import experiment, gitops, sandbox, telemetry
from aie.lab.assets import traffic

REPOS = Path(os.environ.get("REPOS_ROOT", "/repos"))
NETWORK = os.environ.get("TELEMETRY_NETWORK", "aie_telemetry")


def incident_row(conn, incident):
    row = conn.execute("SELECT * FROM incidents WHERE id = %s", (incident,)).fetchone()
    if not row or not row["head"]:
        raise ValueError("incident is not captured")
    return {**row, "repo": REPOS / incident}


def put_tree(repo, tree):
    return gitops.materialise(repo, tree, experiment.TREES)


def capture(conn, job):
    """Deploy last-good then HEAD with the same traffic, and store the telemetry."""
    from shopgen.generate import build
    from shopgen.scenarios import BY_ID
    scenario = BY_ID[job["request"]["incident"]]
    info = build(scenario, REPOS / scenario.id)
    script = experiment.put_input(scenario.id, traffic.record(scenario.seed, scenario.coupon))
    ch = telemetry.client()
    telemetry.prepare(ch, scenario.id)
    measured = {}
    for phase, sha in (("before", info["good"]), ("after", info["head"])):
        tree = put_tree(REPOS / scenario.id, gitops.tree_for(REPOS / scenario.id, sha))
        measured[phase] = sandbox.run(tree, script, telemetry={
            "environment": scenario.id, "revision": phase, "network": NETWORK})
        if not measured[phase].get("healthy"):
            raise RuntimeError(f"capture {phase}: {measured[phase]}")
    spans = telemetry.load(ch, scenario.id)
    conn.execute("UPDATE incidents SET status = 'open', signal = %s, good = %s, head = %s, script = %s, before = %s, "
                 "after = %s, commits = %s WHERE id = %s",
                 (Jsonb(scenario.signal), info["good"], info["head"], script, Jsonb(measured["before"]),
                  Jsonb(measured["after"]), Jsonb(gitops.recent(REPOS / scenario.id, info["good"], info["head"])),
                  scenario.id))
    conn.execute("DELETE FROM chunks WHERE incident_id = %s", (scenario.id,))
    return {"spans": spans}


def save_run(job, inc, run):
    with db.connect() as c:
        c.execute("INSERT INTO runs (job_id, condition, rep, present, value, attempts, tree, result) "
                  "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                  (job["id"], run["condition"], run["rep"], run["present"], run["value"], run["attempts"],
                   run["tree"], Jsonb(run["result"])))
        db.audit(c, "lab", "run", incident=inc["id"], investigation=job["investigation_id"],
                 job=job["id"], condition=run["condition"], rep=run["rep"], present=run["present"])


def stored_runs(conn, job):
    return conn.execute("SELECT * FROM runs WHERE job_id = %s", (job["id"],)).fetchall()


def matrix(conn, job):
    """A controlled experiment. Finished runs are stored one by one, so a restart continues."""
    req, inc = job["request"], incident_row(conn, job["request"]["incident"])
    plan = job["plan"]
    if not plan:
        plan = gitops.plan(inc["repo"], inc["head"], inc["good"], req["suspects"], req["seed"])
        for i, single in enumerate(plan["suspects"] if len(plan["suspects"]) > 1 else ()):
            plan["trees"][f"ONLY_{i}"] = gitops.tree_for(inc["repo"], inc["head"], reverse=[single])
        conn.execute("UPDATE jobs SET plan = %s WHERE id = %s", (Jsonb(plan), job["id"]))
    conditions = req["conditions"] + [c for c in plan["trees"] if c.startswith("ONLY_")]
    runs = experiment.execute({**plan, "repo": inc["repo"]}, inc["script"], inc["signal"], reps=req["reps"],
                              seed=req["seed"], conditions=conditions, done=stored_runs(conn, job),
                              on_run=lambda run: save_run(job, inc, run))
    out = {"tally": judge.tally(runs), "control": plan["control"], "suspects": plan["suspects"]}
    side_effects = judge.collateral(runs)
    if len(plan["suspects"]) > 1:
        singles = [[{**r, "condition": "REVERT"} for r in runs if r["condition"] == f"ONLY_{i}"]
                   for i in range(len(plan["suspects"]))]
        out["label"] = judge.label_joint([r for r in runs if not r["condition"].startswith("ONLY_")], singles)
        out["singles"] = [judge.tally(s)["REVERT"] for s in singles]
    else:
        out["label"] = judge.label(runs, req["reps"])
    out["side_effects"], out["label"] = side_effects, judge.cap(out["label"], side_effects)
    return out


def verify(conn, job):
    """Measure a proposed fix: the failure signal must be gone and nothing else may break."""
    req, inc = job["request"], incident_row(conn, job["request"]["incident"])
    known = [c["sha"] for c in gitops.recent(inc["repo"], inc["good"], inc["head"])]
    try:
        tree, diff = gitops.fix_tree(inc["repo"], inc["head"], req["edits"], req["revert"], known)
    except (gitops.GitError, OSError, ValueError) as exc:
        return {"ok": False, "rejected": str(exc)}
    runs = experiment.execute({"trees": {"FIXED": tree}, "repo": inc["repo"]}, inc["script"], inc["signal"],
                              reps=judge.REPS, seed=1, conditions=["FIXED"], done=stored_runs(conn, job),
                              on_run=lambda run: save_run(job, inc, run))
    worse = judge.repeated_breaches([r["result"] for r in runs])
    absent = sum(r["present"] is False for r in runs)
    return {"ok": absent == judge.REPS and not worse, "tree": tree, "diff": diff, "absent": absent,
            "runs": len(runs), "new_breaches": worse}


def attack(conn, job):
    """Run attacker checks on the fix and on last-good. A finding fails on the fix and passes on last-good."""
    req, inc = job["request"], incident_row(conn, job["request"]["incident"])
    name = experiment.put_input(f"checks-{hashlib.sha256(json.dumps(req['checks']).encode()).hexdigest()[:16]}",
                                req["checks"])
    good = put_tree(inc["repo"], gitops.tree_for(inc["repo"], inc["good"]))
    put_tree(inc["repo"], req["tree"])
    rounds = []
    for _ in range(3):  # a catch is only believed if it repeats
        rounds.append({"good": run_checks(good, inc["script"], name), "fix": run_checks(req["tree"], inc["script"], name)})
        if all(judge.attack_verdict(rounds[0]["good"][c["name"]]["outcome"], rounds[0]["fix"][c["name"]]["outcome"])
               != "caught" for c in req["checks"]):
            break
    rows = []
    for check in req["checks"]:
        n = check["name"]
        verdict = judge.settle_attacks([(r["good"][n]["outcome"], r["fix"][n]["outcome"]) for r in rounds])
        rows.append({"name": n, "verdict": verdict, "good": rounds[-1]["good"][n], "fix": rounds[-1]["fix"][n],
                     "rounds": len(rounds)})
    return {"checks": rows}


def run_checks(tree, script, name) -> dict:
    """Never treats a sandbox that did not work as a passed or discarded check."""
    for _ in range(3):
        out = sandbox.run(tree, script, check=name)
        if out.get("healthy"):
            return {c["name"]: c for c in out["checks"]}
    raise RuntimeError(f"checks could not run: {out.get('reason')}")


def branch(conn, job):
    req, inc = job["request"], incident_row(conn, job["request"]["incident"])
    fix = conn.execute("SELECT status FROM fixes WHERE id = %s", (req["fix_id"],)).fetchone()
    if not fix or fix["status"] != "approved":
        raise RuntimeError("a person has not approved this fix")
    sha = gitops.make_branch(inc["repo"], inc["head"], req["tree"], req["name"], req["message"])
    conn.execute("UPDATE fixes SET branch = %s WHERE id = %s", (req["name"], req["fix_id"]))
    return {"commit": sha}


KINDS = {"capture": capture, "matrix": matrix, "verify": verify, "attack": attack, "branch": branch}


def take(conn):
    return conn.execute(
        "UPDATE jobs SET status = 'running', started_at = coalesce(started_at, now()) "
        "WHERE id = (SELECT id FROM jobs WHERE status = 'queued' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) "
        "RETURNING *").fetchone()


def main():
    db.init(os.environ.get("MCP_DB_PASSWORD"))
    experiment.install_assets()
    sandbox.sweep()
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'queued' WHERE status = 'running'")  # interrupted by a crash
        while True:
            job = take(conn)
            if not job:
                time.sleep(1)
                continue
            try:
                out, status, error = KINDS[job["kind"]](conn, job), "done", None
            except (gitops.GitError, ValueError) as exc:  # asking again gives the same answer
                out, status, error = None, "failed", str(exc)[:1500]
            except Exception as exc:
                traceback.print_exc()
                sandbox.sweep()
                out, error = None, str(exc)[:1500]
                status = "queued" if job["attempts"] + 1 < 3 else "failed"
                conn.execute("UPDATE jobs SET attempts = attempts + 1 WHERE id = %s", (job["id"],))
            if job["kind"] == "capture" and status == "failed":
                conn.execute("UPDATE incidents SET status = 'failed' WHERE id = %s", (job["request"]["incident"],))
            conn.execute("UPDATE jobs SET status = %s, output = %s, error = %s, finished_at = now() WHERE id = %s",
                         (status, Jsonb(db.clean(out)), error, job["id"]))
            db.audit(conn, "lab", f"job:{job['kind']}", incident=job["request"].get("incident"),
                     investigation=job["investigation_id"], job=job["id"], status=status, error=error)


if __name__ == "__main__":
    main()
