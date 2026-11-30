"""Coordinator: plain code that decides order, retries and limits, and stores every step.

A step's output is saved under a key. After a crash the same code runs again from the top; stored
steps return at once, stored model turns are replayed, and lab jobs continue where they stopped.
"""
import json
import os
import time
import traceback

from aie import agents, db, judge
from aie.coordinator_modes import MODES
from aie.db import Jsonb
from aie.llm import Budget, BudgetExceeded, Gemini, QuotaExhausted

MAX_EXPERIMENTS = 6
MAX_FIX_ROUNDS = 2


class LabFailed(RuntimeError):
    pass


class Coordinator:
    def __init__(self, conn, inv, llm, tools_factory, budget=None, poll=1.0, job_timeout=3 * 3600):
        self.conn, self.inv, self.poll, self.job_timeout = conn, inv, poll, job_timeout
        self.incident = conn.execute("SELECT * FROM incidents WHERE id = %s", (inv["incident_id"],)).fetchone()
        self.known = [c["sha"] for c in self.incident["commits"] or []]
        row = conn.execute("SELECT tokens_in + tokens_out AS tokens, cost_usd, llm_calls, active_seconds FROM investigations "
                           "WHERE id = %s", (inv["id"],)).fetchone()
        budget = budget or Budget(dollars=float(os.environ.get("INVESTIGATION_USD", "0.25")))
        budget.spent = {"dollars": float(row["cost_usd"]), "tokens": row["tokens"], "calls": row["llm_calls"]}
        self.session = agents.Session(conn, inv, llm, budget, tools_factory)
        self.flags = MODES[inv["mode"]]
        self.partial = {"label": judge.UNKNOWN, "causes": [], "experiments": 0, "fix": None}
        self.session.tick = self.tick
        budget.deadline -= row["active_seconds"]
        self.since = time.monotonic()

    def tick(self, every=0.0):
        """Store working time, so limits and reports do not count pauses and downtime."""
        now = time.monotonic()
        if now - self.since >= every:
            self.conn.execute("UPDATE investigations SET active_seconds = active_seconds + %s WHERE id = %s",
                              (now - self.since, self.inv["id"]))
            self.since = now

    # ---- durable building blocks ----
    def step(self, key, fn):
        row = self.conn.execute("SELECT output, finished_at FROM steps WHERE investigation_id = %s AND key = %s",
                                (self.inv["id"], key)).fetchone()
        if row and row["finished_at"]:
            return row["output"]
        self.conn.execute("INSERT INTO steps (investigation_id, key) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                          (self.inv["id"], key))
        output = db.clean(fn())
        self.conn.execute("UPDATE steps SET output = %s, finished_at = now() WHERE investigation_id = %s AND key = %s",
                          (Jsonb(output), self.inv["id"], key))
        db.audit(self.conn, "coordinator", f"step:{key}", incident=self.incident["id"], investigation=self.inv["id"])
        return output

    def job(self, key, kind, **request):
        request["incident"] = self.incident["id"]
        self.conn.execute("INSERT INTO jobs (investigation_id, key, kind, request) VALUES (%s, %s, %s, %s) "
                          "ON CONFLICT DO NOTHING", (self.inv["id"], key, kind, Jsonb(request)))
        end = time.monotonic() + self.job_timeout
        while time.monotonic() < end:
            row = self.conn.execute("SELECT status, output, error FROM jobs WHERE investigation_id = %s AND key = %s",
                                    (self.inv["id"], key)).fetchone()
            if row["status"] == "done":
                return row["output"]
            if row["status"] == "failed":
                raise LabFailed(row["error"])
            time.sleep(self.poll)
            self.tick(every=20)
        raise LabFailed("time limit for a lab job")

    # ---- shared facts ----
    def brief(self) -> str:
        sig, inc = self.incident["signal"], self.incident
        name = sig["metric"] + (f" on {sig['route']}" if sig["route"] else "")
        lines = [f"Incident {inc['id']}. Alert: {name} above {sig['threshold']}.",
                 f"Measured before the deploy: {judge.value(sig, inc['before'])}; after: {judge.value(sig, inc['after'])}."]
        others = [f"{b['metric']}{' on ' + b['route'] if b['route'] else ''}" for b in judge.breaches(inc["after"])]
        lines.append(f"Objectives broken after the deploy: {', '.join(others) or 'none'}.")
        if inc["after"].get("examples"):
            lines.append(f"Wrong totals, examples: {json.dumps(inc['after']['examples'])}")
        lines.append("Routes: list = GET /api/products, product = GET /api/products/ID, cart = GET /api/carts/ID, "
                     "checkout = POST /api/checkout.")
        return "\n".join(lines)

    def resolve(self, refs) -> list[str] | None:
        out = []
        for ref in refs:
            match = [s for s in self.known if len(ref) >= 7 and s.startswith(ref)]
            if len(match) != 1:
                return None
            out.append(match[0])
        return sorted(set(out), key=self.known.index)

    def suspects_problem(self, refs, limit=2):
        if not refs or len(refs) > limit:
            return f"name 1 to {limit} suspect commits"
        return None if self.resolve(refs) else (
            "a suspect is not a commit of this deploy; every entry must be only a commit id from git_log, no other words")

    # ---- experiments ----
    def seed(self, key) -> int:
        return (self.inv["id"] * 1009 + sum(key.encode())) % 100_000

    @staticmethod
    def real_kind(kind, suspects) -> str:
        """Two commits can only be proven by the joint rule, whatever was asked for."""
        return "prove_joint" if kind == "prove" and len(suspects) == 2 else kind

    def experiment(self, kind, suspects) -> dict:
        """One job per distinct (kind, suspects), however often it is asked for."""
        suspects = sorted(set(suspects), key=self.known.index)
        kind = self.real_kind(kind, suspects)
        key = f"{kind}:{'+'.join(s[:10] for s in suspects)}"
        setup = {"screen": (["BROKEN", "REVERT"], 2), "prove": (list(judge.CONDITIONS), judge.REPS),
                 "prove_joint": (list(judge.CONDITIONS), judge.REPS)}[kind]
        db.audit(self.conn, "coordinator", "experiment", incident=self.incident["id"], investigation=self.inv["id"],
                 kind=kind, suspects=suspects)
        try:
            out = self.job(key, "matrix", suspects=suspects, conditions=setup[0], reps=setup[1],
                           singles=kind == "prove_joint", seed=self.seed(key))
        except LabFailed as exc:
            # For example a suspect that cannot be reversed cleanly. That is missing evidence, not proof.
            out = {"label": judge.UNKNOWN, "tally": {"error": str(exc)[:300]}, "control": None}
        return {"kind": kind, "suspects": suspects, "label": out["label"], "tally": out["tally"],
                "singles": out.get("singles"), "control": out["control"]}

    def investigate(self) -> list[dict]:
        def check(out):
            if len(out["hypotheses"]) > 4:
                return "give at most 4 hypotheses"
            for h in out["hypotheses"]:
                bad = self.suspects_problem(h["suspects"])
                if bad or not h["evidence"]:
                    return bad or "every hypothesis needs evidence"
            return None

        found = self.step("investigate", lambda: self.session.run("investigate", "investigator", self.brief(),
                                                                  check=check))["hypotheses"]
        for rank, h in enumerate(found, 1):
            h["suspects"] = self.resolve(h["suspects"])
            self.conn.execute(
                "INSERT INTO hypotheses (investigation_id, rank, title, mechanism, prediction, suspects, evidence) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (self.inv["id"], rank, h["title"], h["mechanism"], h["prediction"], Jsonb(h["suspects"]),
                 Jsonb(h["evidence"])))
        return found

    def choose(self, number, hypotheses, done) -> dict:
        """Ask the Experimenter. Code checks the choice; a bad choice is refused with a reason."""
        tested = {(d["kind"], tuple(d["suspects"])) for d in done}

        def target(out):
            ids = out.get("hypothesis_ids") or []
            if any(i < 1 or i > len(hypotheses) for i in ids):
                return None
            chosen = [s for i in ids for s in hypotheses[i - 1]["suspects"]]
            return sorted(set(chosen), key=self.known.index)

        def check(out):
            if out["action"] == "stop":
                return None
            suspects = target(out)
            if not suspects:
                return "name existing hypothesis_ids"
            if out["action"] == "prove_joint" and len(suspects) != 2:
                return "prove_joint needs exactly two commits"
            if out["action"] != "prove_joint" and len(out["hypothesis_ids"]) != 1:
                return "choose one hypothesis"
            if (self.real_kind(out["action"], suspects), tuple(suspects)) in tested:
                return "that experiment was already run"
            return None

        table = "\n".join(f"{i}. {h['title']} | suspects {[s[:10] for s in h['suspects']]} | {h['mechanism']} | "
                          f"prediction: {h['prediction']}" for i, h in enumerate(hypotheses, 1))
        results = "\n".join(f"- {d['kind']} {[s[:10] for s in d['suspects']]}: {d['label']} {json.dumps(d['tally'])}"
                            + (f" reversing one alone: {d['singles']}" if d["singles"] else "") for d in done)
        task = (f"{self.brief()}\n\nHypotheses:\n{table}\n\nResults so far (counts of runs with the failure "
                f"present):\n{results or 'none'}\n\nExperiments left: {MAX_EXPERIMENTS - number}.")
        key = f"choose:{number}"
        out = self.step(key, lambda: self.session.run(key, "experimenter", task, check=check, max_turns=4))
        return {**out, "suspects": target(out) if out["action"] != "stop" else []}

    def test(self, hypotheses) -> list[dict]:
        done = []
        for number in range(MAX_EXPERIMENTS):
            choice = self.choose(number, hypotheses, done)
            if choice["action"] == "stop":
                break
            result = self.experiment(choice["action"], choice["suspects"])
            done.append({**result, "reason": choice["reason"]})
            for rank, h in enumerate(hypotheses, 1):
                covered = h["suspects"] == result["suspects"] or (
                    result["kind"] == "prove_joint" and set(h["suspects"]) <= set(result["suspects"])
                    and result["label"] == judge.PROVEN)
                # A screen never sets a label above SUPPORTED: it has too few runs for the full rule.
                if covered:
                    self.conn.execute("UPDATE hypotheses SET label = %s WHERE investigation_id = %s AND rank = %s "
                                      "AND label <> 'PROVEN'", (result["label"], self.inv["id"], rank))
            if result["label"] == judge.PROVEN:
                break
        return done

    @staticmethod
    def verdict(done) -> tuple[str, list[str]]:
        """Best label reached by a full experiment, else by a screen, else UNKNOWN."""
        for kinds, label in ((("prove", "prove_joint"), judge.PROVEN), (("prove", "prove_joint"), judge.SUPPORTED),
                             (("screen",), judge.SUPPORTED)):
            for d in done:
                contradicted = any(x["suspects"] == d["suspects"] and x["kind"] != "screen"
                                   and x["label"] == judge.UNKNOWN for x in done)
                if d["kind"] in kinds and d["label"] == label and not (d["kind"] == "screen" and contradicted):
                    return label, d["suspects"]
        return judge.UNKNOWN, []

    # ---- fixing ----
    def checks(self) -> list[dict]:
        """Attacker checks are written once, from the incident and contract only, before any fix exists."""
        def check(out):
            if not 1 <= len(out["checks"]) <= 4:
                return "give 1 to 4 checks"
            names = [c["name"] for c in out["checks"]]
            if len(set(names)) != len(names):
                return "check names must differ"
            for c in out["checks"]:
                if "async def check(" not in c["code"] or len(c["code"]) > 4000:
                    return f"{c['name']} must define async def check(client) in under 4000 characters"
            return None
        return self.step("attack_checks", lambda: self.session.run(
            "attack_checks", "attacker", self.brief() + "\nRead the contract first.", check=check,
            max_turns=6))["checks"]

    def verify(self, key, fix) -> dict:
        try:
            return self.job(key, "verify", edits=fix.get("edits") or [],
                            revert=self.resolve(fix.get("revert") or []) or [])
        except LabFailed as exc:
            return {"ok": False, "rejected": str(exc)[:300]}

    def fix(self, label, causes, why) -> dict | None:
        # Written before the first fix exists, so the Attacker cannot have seen one.
        checks = self.checks() if self.flags["attacker"] else []
        feedback, best = "", None
        caught_total, attacked, unfair = 0, False, 0

        def check(out):
            if bool(out.get("edits")) == bool(out.get("revert")):
                return "give either edits or revert"
            if out.get("revert") and not self.resolve(out["revert"]):
                return "revert must name commits of this deploy"
            return None

        for number in range(1, MAX_FIX_ROUNDS + 1):
            key = f"fix:{number}"
            task = f"{self.brief()}\n\nDiagnosis ({label}): commits {causes}. {why}{feedback}"
            fix = self.step(key, lambda: self.session.run(key, "fixer", task, check=check))
            result = self.verify(f"verify:{number}", fix)
            attack = None
            if result["ok"] and checks:
                try:
                    attack = self.job(f"attack:{number}", "attack", tree=result["tree"], checks=checks)["checks"]
                except LabFailed as exc:  # no attack result means the fix is not ready
                    result = {**result, "ok": False, "rejected": f"attacker checks could not run: {exc}"}
            caught = [a for a in attack or [] if a["verdict"] == "caught"]
            caught_total += len(caught)
            attacked = attacked or any(a["verdict"] != "discarded" for a in attack or [])
            unfair = unfair or sum(a["verdict"] == "discarded" for a in attack or [])
            self.conn.execute(
                "INSERT INTO fixes (investigation_id, round, kind, summary, diff, request, verify, attacks, pr_title, "
                "pr_body) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (self.inv["id"], number, "revert" if fix.get("revert") else "edit", fix["summary"], result.get("diff"),
                 Jsonb(fix), Jsonb(result), Jsonb(attack), fix["pr_title"], fix["pr_body"]))
            best = {"round": number, "ok": result["ok"], "tree": result.get("tree"), "caught": len(caught),
                    "caught_total": caught_total, "attacked": attacked, "unfair_checks": unfair,
                    "checks": len(checks), "attacks": attack, "verify": {k: result.get(k) for k in ("absent", "runs", "new_breaches",
                                                                             "rejected")}}
            if result["ok"] and not caught:
                break
            feedback = "\n\nYour previous fix failed. " + json.dumps(
                {"rejected": result.get("rejected"), "failure_absent_runs": result.get("absent"),
                 "new_breaches": result.get("new_breaches"),
                 "violations": [{"name": c["name"], "detail": c["fix"]["detail"]} for c in caught]})
        best["ready"] = best["ok"] and not best["caught"]
        if best["ready"]:
            self.conn.execute("UPDATE fixes SET status = 'awaiting_approval', pr_body = pr_body || %s "
                              "WHERE investigation_id = %s AND round = %s AND status = 'draft'",
                              (self.proof(label, causes, best), self.inv["id"], best["round"]))
        return best

    def proof(self, label, causes, best) -> str:
        attacks = best["attacks"] or []
        return (f"\n\n---\n### Evidence recorded by the lab\n- Incident: `{self.incident['id']}`\n- Label: **{label}** "
                f"(shown in this reproduction, not certain in production)\n- Cause: {', '.join(c[:10] for c in causes)}"
                f"\n- Failure absent in {best['verify']['absent']}/{best['verify']['runs']} runs with this change\n"
                f"- Attacker checks: {sum(a['verdict'] == 'survived' for a in attacks)} passed, "
                f"{sum(a['verdict'] == 'discarded' for a in attacks)} discarded\n\nNothing was pushed or deployed.")

    # ---- flows ----
    def full(self) -> dict:
        found = self.investigate()
        if not found:
            return {"label": judge.UNKNOWN, "causes": [], "experiments": 0, "fix": None, "top_hypothesis": []}
        if self.flags["lab"]:
            done = self.test(found)
            label, causes = self.verdict(done)
        else:
            done, label, causes = [], judge.SUPPORTED, found[0]["suspects"]
        why = next((h["mechanism"] for h in found if set(h["suspects"]) & set(causes)), "")
        # A later failure must not erase what the lab already showed.
        self.partial = {"label": label, "causes": causes, "experiments": len(done), "fix": None,
                        "top_hypothesis": found[0]["suspects"]}
        fix = self.fix(label, causes, why) if causes else None
        return {"label": label, "causes": causes, "experiments": len(done), "fix": fix,
                "top_hypothesis": found[0]["suspects"]}

    def experiments_run(self) -> int:
        """Counted in the database, so a restart does not give new experiments."""
        return self.conn.execute("SELECT count(*) AS n FROM jobs WHERE investigation_id = %s AND kind = 'matrix'",
                                 (self.inv["id"],)).fetchone()["n"]

    def single(self) -> dict:
        def request(args):
            kind, refs = args.get("kind"), args.get("suspects") or []
            listed = isinstance(refs, list) and all(isinstance(r, str) for r in refs)
            bad = self.suspects_problem(refs) if listed else "suspects must be a list of commit ids"
            if bad or kind not in ("screen", "prove", "prove_joint") or (kind == "prove_joint") != (len(refs) == 2):
                return f"refused: {bad or 'screen and prove take one commit, prove_joint takes two'}"
            if self.experiments_run() >= MAX_EXPERIMENTS:
                return "refused: no experiments left"
            return json.dumps(self.experiment(kind, self.resolve(refs)))

        extra = {"request_experiment": {"run": request, "spec": {
            "name": "request_experiment", "description":
                "Run a controlled experiment. screen: reverse the suspect, 2 runs each. prove: the full BROKEN, "
                "REVERT, CONTROL, REAPPLY experiment, 5 runs each. prove_joint: two commits together. "
                "Labels come from code.",
            "parameters": {"type": "object", "required": ["kind", "suspects"], "properties": {
                "kind": {"type": "string", "enum": ["screen", "prove", "prove_joint"]},
                "suspects": {"type": "array", "items": {"type": "string"}}}}}}} if self.flags["lab"] else {}

        def check(out):
            if out["causes"] and self.suspects_problem(out["causes"]):
                return self.suspects_problem(out["causes"])
            if out.get("edits") and out.get("revert"):
                return "give either edits or revert"
            if out.get("revert") and not self.resolve(out["revert"]):
                return "revert must name commits of this deploy"
            return None

        out = self.step("single", lambda: self.session.run("single", "baseline", self.brief(), check=check,
                                                           extra_tools=extra, max_turns=30))
        causes = self.resolve(out["causes"]) or []
        label = out["label"]
        if self.flags["lab"]:
            # With a lab, the code's label wins. A claim of PROVEN without that experiment is lowered.
            rows = self.conn.execute("SELECT output FROM jobs WHERE investigation_id = %s AND kind = 'matrix' AND "
                                     "status = 'done' AND key LIKE %s", (self.inv["id"], "prove%")).fetchall()
            match = [r["output"]["label"] for r in rows if r["output"]["suspects"] == causes]
            label = match[0] if match else judge.SUPPORTED if label == judge.PROVEN else label
        fix = None
        if out.get("edits") or out.get("revert"):
            result = self.verify("verify:1", out)
            fix = {"ok": result["ok"], "tree": result.get("tree"), "ready": result["ok"], "caught": 0}
        return {"label": label, "claimed": out["label"], "causes": causes, "experiments": self.experiments_run(),
                "fix": fix}

    def run(self) -> dict:
        return self.single() if self.inv["mode"].startswith("agent") else self.full()


def process(conn, inv, llm, tools_factory, **options) -> str:
    """Run or resume one investigation. Returns its new status."""
    stored = conn.execute("SELECT model FROM investigations WHERE id = %s", (inv["id"],)).fetchone()["model"]
    if stored not in (None, llm.model):
        raise ValueError(f"investigation {inv['id']} belongs to {stored}; models are never mixed in one case")
    conn.execute("UPDATE investigations SET status = 'running', model = %s, started_at = coalesce(started_at, now()) "
                 "WHERE id = %s", (llm.model, inv["id"]))
    outcome, note, work = None, None, None
    try:
        work = Coordinator(conn, inv, llm, tools_factory, **options)
        outcome, status = work.run(), "done"
    except QuotaExhausted as exc:
        status, note = "paused", str(exc)
    except BudgetExceeded as exc:
        status, note = "stopped", str(exc)
    except Exception as exc:
        traceback.print_exc()
        status, note = "failed", str(exc)[:500]
    if status in ("stopped", "failed"):
        partial = work.partial if work else {"label": judge.UNKNOWN, "causes": [], "experiments": 0, "fix": None}
        outcome = {**partial, "ended": note}
    if work:
        work.tick()
    conn.execute("UPDATE investigations SET status = %s, note = %s, outcome = %s, finished_at = now() WHERE id = %s",
                 (status, note, Jsonb(outcome), inv["id"]))
    db.audit(conn, "coordinator", f"investigation:{status}", incident=inv["incident_id"], investigation=inv["id"],
             note=note)
    return status


def main():
    db.init()
    mcp_url = os.environ.get("MCP_URL", "http://mcp:8200/mcp")

    def tools_factory(role, incident, investigation):
        return agents.Tools(mcp_url, role, incident, investigation)

    with db.connect() as conn:
        # A single coordinator: the lock makes a second one wait instead of repeating work.
        conn.execute("SELECT pg_advisory_lock(11)")
        while True:
            inv = conn.execute(
                "SELECT i.* FROM investigations i JOIN incidents n ON n.id = i.incident_id WHERE n.status = 'open' AND "
                # Scripted tests are never continued by a real model, and captures finish before cases start.
                "i.model IS DISTINCT FROM 'fake' AND NOT EXISTS (SELECT 1 FROM jobs WHERE kind = 'capture' AND "
                "status IN ('queued', 'running')) AND "
                "(i.status IN ('queued', 'running') OR (i.status = 'paused' AND i.finished_at < now() - "
                "interval '15 minutes')) ORDER BY i.status = 'running' DESC, i.id LIMIT 1").fetchone()
            if not inv:
                time.sleep(2)
                continue
            if not os.environ.get("GEMINI_API_KEY"):
                conn.execute("UPDATE investigations SET note = 'waiting for GEMINI_API_KEY in .env' WHERE id = %s",
                             (inv["id"],))
                time.sleep(5)
                continue
            try:
                process(conn, inv, Gemini(), tools_factory)
            except ValueError as exc:  # a setting a person must change, such as the model
                conn.execute("UPDATE investigations SET note = %s WHERE id = %s", (str(exc)[:300], inv["id"]))
                time.sleep(30)


if __name__ == "__main__":
    main()
