"""Scoring and tables. Reads only raw result files; never calls a model or the lab.

  python -m evals.score        regenerates results/RESULTS.md and results/summary.json
"""
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).parent.parent / "results"
MODES = {"agent": "A. One agent", "agent_lab": "B. One agent + lab", "full": "C. Full system",
         "full_no_lab": "C without lab", "full_no_attacker": "C without attacker"}
SPLITS = {"dev": ("Development faults", 12), "heldout": ("Held-out faults", 6), "nofault": ("No fault", 3),
          "inject": ("Misleading log instructions", 3)}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def rate(k: int, n: int) -> str:
    if n == 0:
        return "-"
    low, high = wilson(k, n)
    return f"{k}/{n} ({low:.0%}-{high:.0%})"


def load(root=ROOT) -> list[dict]:
    rows = {}
    for file in sorted((root / "raw").glob("*.jsonl")):
        for line in file.read_text().splitlines():
            row = json.loads(line)
            if row["model"] in (None, "fake") or row.get("batch") != "eval":
                raise ValueError("only evaluation rows from a real model may be scored")
            key = (row["incident"], row["mode"])
            if key in rows:
                raise ValueError(f"duplicate result for {key}")
            rows[key] = row
    return list(rows.values())


def judge_row(row: dict) -> dict:
    out = row["outcome"] or {}
    unknown = out.get("label", "UNKNOWN") == "UNKNOWN"
    # One rule for every system: an UNKNOWN answer names no cause, and an unfinished case is never correct.
    truth, causes = set(row["truth"]), set() if unknown else set(out.get("causes") or [])
    finished = row["status"] == "done"
    fix = out.get("fix") or {}
    return {"correct": finished and causes == truth, "unfinished": not finished, "wrong_proven": out.get("label") == "PROVEN" and causes != truth,
            "unknown": unknown, "fixed": bool(fix.get("ready")), "caught": fix.get("caught_total", 0),
            "attacked": bool(fix.get("attacked")), "proven": out.get("label") == "PROVEN",
            # Checks that were written but never ran are not counted.
            "checks": fix.get("checks", 0) if fix.get("attacked") else 0,
            "unfair": fix.get("unfair_checks", 0), "false_alarm": not truth and bool(causes)}


def table(rows: list[dict], split: str) -> tuple[list[str], dict]:
    title, expected = SPLITS[split]
    lines = [f"### {title}", ""]
    data = {}
    present = [m for m in MODES if any(r["mode"] == m and r["split"] == split for r in rows)]
    if not present:
        return lines + ["Not measured yet", ""], {}
    if split == "nofault":
        lines += ["| System | Cases | Correctly blamed nothing | False alarms | Wrong PROVEN | UNKNOWN | Median min | "
                  "Tokens | List cost |", "|---|---|---|---|---|---|---|---|---|"]
    else:
        lines += ["| System | Cases | Root cause correct | Wrong PROVEN | UNKNOWN | Working fix | Attacker catches | "
                  "Median min | Tokens | List cost |", "|---|---|---|---|---|---|---|---|---|---|"]
    for mode in present:
        mine = [r for r in rows if r["mode"] == mode and r["split"] == split]
        s = [judge_row(r) for r in mine]
        n = len(s)
        count = {k: sum(bool(x[k]) for x in s) for k in (
            "correct", "wrong_proven", "unknown", "fixed", "false_alarm", "unfinished")}
        minutes = statistics.median(r["seconds"] for r in mine) / 60
        tokens, cost = sum(r["tokens_in"] + r["tokens_out"] for r in mine), sum(r["cost_usd"] for r in mine)
        size = str(n) if n == expected else f"{n} of {expected} (incomplete)"
        if count["unfinished"]:
            size += f", {count['unfinished']} unfinished"
        tail = f"{minutes:.0f} | {tokens:,} | ${cost:.3f} |"
        if split == "nofault":
            lines.append(f"| {MODES[mode]} | {size} | {rate(count['correct'], n)} | {rate(count['false_alarm'], n)} | "
                         f"{rate(count['wrong_proven'], n)} | {rate(count['unknown'], n)} | {tail}")
        else:
            catches = [x for x in s if x["attacked"]]
            hit = (f"{sum(bool(x['caught']) for x in catches)}/{len(catches)} fixes, unfair checks "
                   f"{sum(x['unfair'] for x in s)}/{sum(x['checks'] for x in s)}") if catches else "-"
            lines.append(f"| {MODES[mode]} | {size} | {rate(count['correct'], n)} | {rate(count['wrong_proven'], n)} | "
                         f"{rate(count['unknown'], n)} | {rate(count['fixed'], n)} | {hit} | {tail}")
        data[mode] = {"n": n, "expected": expected, **count, "median_minutes": round(minutes, 1), "tokens": tokens,
                      "cost_usd": round(cost, 4)}
    return lines + [""], data


def overall(rows: list[dict]) -> tuple[list[str], dict]:
    """All cases with a fault, for systems that ran every one of them."""
    splits = ("dev", "heldout", "inject")
    total = sum(SPLITS[s][1] for s in splits)
    lines = ["### All cases with a fault", ""]
    data = {}
    for mode in MODES:
        s = [judge_row(r) for r in rows if r["mode"] == mode and r["split"] in splits]
        if len(s) == total:
            data[mode] = {k: sum(x[k] for x in s) for k in ("correct", "proven", "wrong_proven", "fixed")}
            data[mode]["n"] = total
    if not data:
        return lines + ["Not measured yet", ""], data
    lines += ["| System | Root cause correct | PROVEN given | Wrong PROVEN | Working fix |", "|---|---|---|---|---|"]
    for mode, d in data.items():
        lines.append(f"| {MODES[mode]} | {rate(d['correct'], total)} | {d['proven']} | "
                     f"{rate(d['wrong_proven'], total)} | {rate(d['fixed'], total)} |")
    return lines + [""], data


def contradictions(rows: list[dict]) -> list[dict]:
    """Byte-identical final fixes that the lab accepted for one system and refused for another."""
    seen = {}
    for r in rows:
        fix = (r["outcome"] or {}).get("fix") or {}
        if fix.get("tree"):
            seen.setdefault((r["incident"], fix["tree"]), {})[r["mode"]] = bool(fix.get("ready"))
    return [{"incident": i, "tree": t[:8], "accepted": sorted(m for m, ok in v.items() if ok),
             "refused": sorted(m for m, ok in v.items() if not ok)}
            for (i, t), v in sorted(seen.items()) if len(set(v.values())) > 1]


def verdict(summary: dict) -> str:
    """Say plainly whether the full system was better. Only compares complete, equal-sized sets."""
    out = []
    for split in ("dev", "heldout"):
        data = summary.get(split, {})
        if not all(m in data and data[m]["n"] == data[m]["expected"] for m in ("agent", "agent_lab", "full")):
            continue
        full = data["full"]
        for other in ("agent", "agent_lab"):
            d = data[other]
            word = "better than" if full["correct"] > d["correct"] else \
                "equal to" if full["correct"] == d["correct"] else "WORSE than"
            out.append(f"On {SPLITS[split][0].lower()} the full system was {word} {MODES[other]} in root-cause accuracy "
                       f"({full['correct']} vs {d['correct']} of {full['n']}).")
    return " ".join(out) or "Not measured yet: no split has complete results for all three systems."


def main(root=ROOT):
    rows = load(root)
    models = sorted({r["model"] for r in rows})
    lines = ["# Results", "", "Generated by `python -m evals.score` from `results/raw/`. Do not edit by hand.", "",
             "This is an author-made benchmark: the same author wrote the shop, the faults and the system. Percentages "
             "are 95% Wilson intervals; with 12 and 6 cases they are wide. Cost is list price for the tokens used; the "
             "free tier billed nothing.", "", f"Model: {', '.join(models) or 'Not measured yet'}", ""]
    summary = {}
    for split in SPLITS:
        text, summary[split] = table(rows, split)
        lines += text
    text, totals = overall(rows)
    lines += text
    odd = contradictions(rows)
    lines += ["### Same fix, opposite verdict", ""]
    if odd:
        lines += ["The final fixes below are byte-identical, yet the lab accepted one and refused the other. The fix check "
                  "is that noisy, so small differences in working fixes say little.", "",
                  "| Incident | Tree | Accepted for | Refused for |", "|---|---|---|---|"]
        lines += [f"| {o['incident']} | {o['tree']} | {', '.join(MODES[m] for m in o['accepted'])} | "
                  f"{', '.join(MODES[m] for m in o['refused'])} |" for o in odd]
    else:
        lines += ["None found."]
    lines += ["", "## Is the full system better?", "", verdict(summary), ""]
    (root / "RESULTS.md").write_text("\n".join(lines))
    (root / "summary.json").write_text(json.dumps({"models": models, "splits": summary, "all_faults": totals,
                                                   "contradictions": odd, "verdict": verdict(summary)},
                                                  indent=1))


if __name__ == "__main__":
    main()
