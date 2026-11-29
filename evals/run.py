"""Queue, watch and export the evaluation. Runs inside the lab image (the only one that knows the answers).

  python evaluate.py estimate                      expected calls, tokens, time, list cost
  python evaluate.py queue dev agent,agent_lab,full
  python evaluate.py export                        write raw results of finished investigations
"""
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from aie import db
from aie.coordinator_modes import MODES
from aie.db import Jsonb
from evals.score import SPLITS
from shopgen.generate import build
from shopgen.scenarios import BY_ID, SCENARIOS

RAW = Path("/app/results/raw")
TOTAL_LIMIT = 5.0
# Rough per-case guesses (calls, tokens, lab minutes) used only for the estimate before any run.
GUESS = {"agent": (9, 60_000, 4), "agent_lab": (12, 110_000, 25), "full": (20, 150_000, 30),
         "full_no_lab": (15, 100_000, 6), "full_no_attacker": (18, 130_000, 28)}


def estimate(modes=("agent", "agent_lab", "full")):
    total = 0.0
    for mode in modes:
        calls, tokens, minutes = GUESS[mode]
        n = len(SCENARIOS)
        cost = n * (tokens * 0.9 * 0.30 + tokens * 0.1 * 2.50) / 1e6
        total += cost
        print(f"{mode}: {n} cases, about {n * calls} model calls, {n * tokens:,} tokens, {n * minutes / 60:.0f} h of "
              f"lab time, ${cost:.2f} at list price")
    print(f"Total about ${total:.2f} at list price ($0 on the free tier). Hard limit ${TOTAL_LIMIT}.")


def queue(split, modes):
    if split not in SPLITS or any(m not in MODES for m in modes):
        raise SystemExit("unknown split or mode")
    with db.connect() as c, c.transaction():  # all or nothing, so a set can never be half queued
        for s in [s for s in SCENARIOS if s.split == split]:
            old = c.execute("SELECT mode FROM investigations WHERE incident_id = %s AND batch = 'eval'",
                            (s.id,)).fetchall()
            if split == "heldout" and {r["mode"] for r in old} & set(modes):
                raise SystemExit("the held-out set was already run in this mode; it runs once")
            if not c.execute("SELECT 1 FROM incidents WHERE id = %s AND status = 'open'", (s.id,)).fetchone():
                c.execute("INSERT INTO incidents (id, status) VALUES (%s, 'capturing') ON CONFLICT (id) DO UPDATE SET "
                          "status = 'capturing'", (s.id,))
                c.execute("INSERT INTO jobs (kind, request) VALUES ('capture', %s)", (Jsonb({"incident": s.id}),))
            for mode in modes:
                if mode not in {r["mode"] for r in old}:
                    c.execute("INSERT INTO investigations (incident_id, mode, batch) VALUES (%s, %s, 'eval')", (s.id, mode))
    print(f"queued {split}: {', '.join(modes)}")


def export():
    RAW.mkdir(parents=True, exist_ok=True)
    with db.connect() as c:
        rows = c.execute(
            "SELECT * FROM investigations WHERE status IN ('done', 'stopped', 'failed') AND batch = 'eval' "
            "AND model IS DISTINCT FROM 'fake' AND model IS NOT NULL ORDER BY id").fetchall()
    out = {split: [] for split in SPLITS}
    for r in rows:
        s = BY_ID[r["incident_id"]]
        truth = build(s, Path("/tmp/truth") / s.id)["causes"]
        out[s.split].append({
            "incident": s.id, "split": s.split, "mode": r["mode"], "model": r["model"], "status": r["status"],
            "batch": r["batch"], "note": r["note"], "truth": truth, "outcome": r["outcome"], "tokens_in": r["tokens_in"],
            "tokens_out": r["tokens_out"], "cost_usd": float(r["cost_usd"]), "llm_calls": r["llm_calls"],
            "seconds": r["active_seconds"],  # working time, without pauses for quota
            "finished_at": r["finished_at"].isoformat()})
    for split, items in out.items():
        if items:
            (RAW / f"{split}.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
    print({k: len(v) for k, v in out.items()}, datetime.now(UTC).isoformat())


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "estimate":
        estimate()
    elif command == "queue":
        queue(sys.argv[2], sys.argv[3].split(","))
    elif command == "export":
        export()
    else:
        raise SystemExit(__doc__)
