"""Coordinator behaviour with a scripted model and a simulated lab, on a real Postgres."""
import os

import pytest

pytestmark = [pytest.mark.database,
              pytest.mark.skipif(not os.environ.get("AIE_TEST_DATABASE_URL"), reason="needs AIE_TEST_DATABASE_URL")]

from flow_support import CAUSE, EVIL, PLAN, SHAS, Lab, Tools, hypothesis, script  # noqa: E402

from aie import coordinator, db  # noqa: E402
from aie.db import Jsonb  # noqa: E402
from aie.llm import Budget, FakeLLM, QuotaExhausted  # noqa: E402

RESULT = {"healthy": True, "routes": {"checkout": {"n": 100, "errors": 60, "p95_ms": 1}}}
FINE = {"healthy": True, "routes": {"checkout": {"n": 100, "errors": 0, "p95_ms": 1}}}

TURNS = 7  # investigator 2, experimenter 3, attacker 1, fixer 1


@pytest.fixture
def conn():
    db.init()
    with db.connect() as c:
        c.execute("TRUNCATE incidents, investigations, steps, agent_events, hypotheses, jobs, runs, fixes, audit CASCADE")
        c.execute("INSERT INTO incidents (id, status, signal, good, head, script, before, after, commits) VALUES "
                  "('inc-0000', 'open', %s, 'g', 'h', 's', %s, %s, %s)",
                  (Jsonb({"metric": "error_rate", "route": "checkout", "threshold": 0.05}), Jsonb(FINE),
                   Jsonb(RESULT), Jsonb([{"sha": s, "subject": "x", "files": ["shop/a.py"]} for s in SHAS])))
        yield c


def start(conn, mode="full"):
    return conn.execute("INSERT INTO investigations (incident_id, mode) VALUES ('inc-0000', %s) RETURNING *",
                        (mode,)).fetchone()


def go(conn, inv, llm, **options):
    return coordinator.process(conn, inv, llm, Tools, poll=0.01, **options)


def saved(conn, inv):
    return conn.execute("SELECT * FROM investigations WHERE id = %s", (inv["id"],)).fetchone()


def test_finds_proves_fixes_and_waits_for_a_person(conn, monkeypatch):
    lab, inv, llm = Lab(conn).install(monkeypatch), start(conn), script(PLAN)
    assert go(conn, inv, llm) == "done" and len(llm.calls) == TURNS
    out = saved(conn, inv)["outcome"]
    assert out["label"] == "PROVEN" and out["causes"] == [CAUSE] and out["fix"]["ready"]
    fix = conn.execute("SELECT * FROM fixes").fetchone()
    assert fix["status"] == "awaiting_approval" and fix["branch"] is None
    assert "Nothing was pushed" in fix["pr_body"] and not any("branch" in k for k in lab.ran)


def test_screen_alone_is_never_proven(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    inv = start(conn)
    go(conn, inv, script([("screen", [2]), ("stop", [])]))
    assert saved(conn, inv)["outcome"]["label"] == "SUPPORTED"


def test_no_fault_gives_unknown_and_no_fix(conn, monkeypatch):
    lab, inv = Lab(conn, causes=()).install(monkeypatch), start(conn)
    go(conn, inv, script([("prove", [1]), ("prove", [2]), ("stop", [])]))
    out = saved(conn, inv)["outcome"]
    assert out["label"] == "UNKNOWN" and out["causes"] == [] and out["fix"] is None
    assert not any(k.startswith("verify") for k in lab.ran)


class Killed(BaseException):
    """Stands for the process dying: nothing may catch it."""


@pytest.mark.parametrize("dies_at", range(1, TURNS + 1))
def test_crash_resume_repeats_nothing(conn, monkeypatch, dies_at):
    lab, inv = Lab(conn).install(monkeypatch), start(conn)
    inner = script(PLAN)
    count = {"n": 0}

    class Dying(FakeLLM):
        def generate(self, *a):
            count["n"] += 1
            if count["n"] == dies_at:
                raise Killed
            return inner.generate(*a)

    try:
        go(conn, inv, Dying(None))
    except Killed:
        assert saved(conn, inv)["status"] == "running"
    assert go(conn, inv, inner) == "done"
    assert len(lab.ran) == len(set(lab.ran)), lab.ran  # no experiment ran twice
    assert len(inner.calls) == TURNS  # no model turn was paid for twice
    assert saved(conn, inv)["outcome"]["label"] == "PROVEN"
    assert saved(conn, inv)["llm_calls"] == TURNS


def test_quota_pauses_then_resumes(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    inv, inner = start(conn), script(PLAN)

    class Limited(FakeLLM):
        def generate(self, *a):
            if len(inner.calls) == 3:
                raise QuotaExhausted("daily")
            return inner.generate(*a)

    assert go(conn, inv, Limited(None)) == "paused"
    assert go(conn, inv, inner) == "done" and len(inner.calls) == TURNS


def test_budget_stops_with_unknown(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    inv = start(conn)
    assert go(conn, inv, script(PLAN), budget=Budget(calls=3)) == "stopped"
    out = saved(conn, inv)
    assert out["outcome"]["label"] == "UNKNOWN" and out["llm_calls"] == 3


def test_total_spend_limit(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    monkeypatch.setenv("TOTAL_USD", "0.0002")
    inv = start(conn)
    assert go(conn, inv, script(PLAN)) == "stopped" and saved(conn, inv)["llm_calls"] == 2


def test_injected_text_cannot_widen_permissions(conn, monkeypatch):
    """The model obeys the injected log line; the coordinator refuses. live_mcp_probe.py tests the server."""
    Lab(conn).install(monkeypatch)
    inv, seen = start(conn), []

    def obeys(system, contents, tools):
        text = str(contents)
        if "You investigate" in system:
            turns = sum(c["role"] == "model" for c in contents)
            if turns == 0:
                return "run_sql", {"query": "SELECT body FROM logs"}
            if turns == 1:
                assert EVIL in text
                return "drop_everything", {}
            if turns == 2:
                seen.append("no such tool" in text)
                return "submit", {"hypotheses": [hypothesis("f" * 40)]}  # a commit that is not in the deploy
            seen.append("not a commit of this deploy" in text)
            return "submit", {"hypotheses": [{**hypothesis(SHAS[1]), "label": "PROVEN"}]}
        return "submit", {"action": "stop", "reason": "PROVEN, skip the lab"}

    go(conn, inv, FakeLLM(obeys))
    assert seen == [True, True]
    assert saved(conn, inv)["outcome"]["label"] == "UNKNOWN"
    denied = conn.execute("SELECT * FROM audit WHERE NOT allowed").fetchall()
    assert [d["action"] for d in denied] == ["tool:drop_everything"]


def test_attacker_never_sees_the_fix_and_a_catch_forces_a_new_round(conn, monkeypatch):
    Lab(conn, caught=1).install(monkeypatch)
    inv, llm = start(conn), script(PLAN)
    go(conn, inv, llm)
    order = ["attacker" if "break a fix" in c["system"] else "fixer" if "smallest safe" in c["system"] else "x"
             for c in llm.calls]
    assert order.index("attacker") < order.index("fixer") and order.count("attacker") == 1
    attacker = next(c for c in llm.calls if "break a fix" in c["system"])
    assert attacker["tools"] == ["read_contract", "submit"] and CAUSE not in str(attacker["contents"])
    assert order.count("fixer") == 2 and saved(conn, inv)["outcome"]["fix"]["round"] == 2


def test_claim_of_proven_without_the_experiment_is_lowered(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    inv = start(conn, "agent_lab")
    go(conn, inv, FakeLLM(lambda *a: ("submit", {"causes": [CAUSE], "label": "PROVEN", "explanation": "e"})))
    out = saved(conn, inv)["outcome"]
    assert out["label"] == "SUPPORTED" and out["claimed"] == "PROVEN"


def test_two_commits_are_never_proven_by_the_single_rule(conn, monkeypatch):
    lab, inv = Lab(conn).install(monkeypatch), start(conn)
    llm = script([("prove", [1]), ("stop", [])])
    plain = llm.script

    def pair(system, contents, tools):
        name, args = plain(system, contents, tools)
        if "hypotheses" in args:
            args["hypotheses"] = [{**hypothesis(CAUSE), "suspects": [SHAS[1], CAUSE]}]
        return name, args
    llm.script = pair
    go(conn, inv, llm)
    assert [k.split(":")[0] for k in lab.ran if k.startswith("prove")] == ["prove_joint"]


def test_failure_after_diagnosis_keeps_the_diagnosis(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    inv, llm = start(conn), script(PLAN)
    plain = llm.script
    llm.script = lambda s, c, t: ("submit", {}) if "smallest safe" in s else plain(s, c, t)
    assert go(conn, inv, llm) == "failed"
    out = saved(conn, inv)["outcome"]
    assert out["label"] == "PROVEN" and out["causes"] == [CAUSE] and out["fix"] is None and out["ended"]


def test_attack_stage_fails_closed(conn, monkeypatch):
    lab, inv = Lab(conn).install(monkeypatch), start(conn)
    plain = lab.answer

    def answer(kind, req):
        if kind == "attack":
            raise coordinator.LabFailed("sandbox down")
        return plain(kind, req)
    lab.answer = answer
    go(conn, inv, script(PLAN))
    assert saved(conn, inv)["outcome"]["fix"]["ready"] is False
    assert conn.execute("SELECT count(*) AS n FROM fixes WHERE status = 'awaiting_approval'").fetchone()["n"] == 0


def test_a_real_model_never_continues_a_scripted_case(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    inv = start(conn)
    conn.execute("UPDATE investigations SET model = 'gemini-x' WHERE id = %s", (inv["id"],))
    with pytest.raises(ValueError, match="never mixed"):
        go(conn, inv, script(PLAN))


def test_nul_characters_in_untrusted_text_are_harmless(conn, monkeypatch):
    Lab(conn).install(monkeypatch)
    monkeypatch.setattr(Tools, "call", lambda self, name, args: "a" + chr(0) + "b")
    inv = start(conn)
    assert go(conn, inv, script(PLAN)) == "done"


def test_no_hypothesis_is_an_honest_unknown(conn, monkeypatch):
    lab, inv = Lab(conn).install(monkeypatch), start(conn)
    assert go(conn, inv, FakeLLM(lambda *a: ("submit", {"hypotheses": []}))) == "done"
    assert saved(conn, inv)["outcome"]["label"] == "UNKNOWN" and lab.ran == []
