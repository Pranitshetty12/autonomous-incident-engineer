"""The Judge: plain code that turns measurements into labels. No AI here."""
CONDITIONS = ("BROKEN", "REVERT", "CONTROL", "REAPPLY")
EXPECTED = {"BROKEN": True, "REVERT": False, "CONTROL": True, "REAPPLY": True}
REPS = 5
PROVEN, SUPPORTED, UNKNOWN = "PROVEN", "SUPPORTED", "UNKNOWN"

# Fixed service objectives, copied from the service contract. Order is alert priority.
OBJECTIVES = (
    {"metric": "double_charged", "route": None, "threshold": 0},
    {"metric": "wrong_total", "route": None, "threshold": 0.01},
    {"metric": "error_rate", "route": "checkout", "threshold": 0.05},
    {"metric": "error_rate", "route": "list", "threshold": 0.05},
    {"metric": "error_rate", "route": "product", "threshold": 0.05},
    {"metric": "error_rate", "route": "cart", "threshold": 0.05},
    {"metric": "stock_drift", "route": None, "threshold": 0},
    {"metric": "p95_ms", "route": "list", "threshold": 1500},
    {"metric": "p95_ms", "route": "product", "threshold": 1500},
    {"metric": "p95_ms", "route": "cart", "threshold": 1500},
    {"metric": "p95_ms", "route": "checkout", "threshold": 1500},
)


def value(signal: dict, result: dict):
    """The measured number for a signal, or None if the run did not produce it."""
    if signal["route"] is None:
        return result.get(signal["metric"])
    route = result.get("routes", {}).get(signal["route"])
    if not route or not route["n"]:
        return None
    if signal["metric"] == "error_rate":
        return route["errors"] / route["n"]
    return route[signal["metric"]]


def present(signal: dict, result: dict):
    """True/False if the failure signal is present/absent; None if the run is not valid."""
    if not result or not result.get("healthy"):
        return None
    measured = value(signal, result)
    return None if measured is None else measured > signal["threshold"]


def breaches(result: dict) -> list[dict]:
    return [o for o in OBJECTIVES if present(o, result)]


def tally(runs: list[dict]) -> dict:
    """Count valid runs and signal presence per condition."""
    out = {c: {"runs": 0, "present": 0} for c in CONDITIONS}
    for run in runs:
        if run["present"] is None or run["condition"] not in out:
            continue
        out[run["condition"]]["runs"] += 1
        out[run["condition"]]["present"] += bool(run["present"])
    return out


def label(runs: list[dict], reps: int = REPS) -> str:
    """Apply the label rules. Anything short of the full rule is never PROVEN."""
    counts = tally(runs)
    full = reps >= REPS and all(
        counts[c]["runs"] == reps and len([r for r in runs if r["condition"] == c]) >= reps
        and counts[c]["present"] == (reps if EXPECTED[c] else 0)
        for c in CONDITIONS)
    if full:
        return PROVEN
    broken, revert = counts["BROKEN"], counts["REVERT"]
    if broken["runs"] < 2 or revert["runs"] < 2:
        return UNKNOWN
    agrees = all(
        not counts[c]["runs"]
        or (counts[c]["present"] / counts[c]["runs"] >= 0.8 if EXPECTED[c]
            else counts[c]["present"] / counts[c]["runs"] <= 0.2)
        for c in CONDITIONS)
    return SUPPORTED if agrees else UNKNOWN


def label_joint(pair_runs: list[dict], single_labels: list[dict], reps: int = REPS) -> str:
    """Two suspects together. `single_labels` holds, per suspect, the runs of reversing it alone.

    The pair is PROVEN only if reversing both satisfies the full rule AND reversing either one
    alone still leaves the failure in every run. Otherwise one of them is not needed.
    """
    base = label(pair_runs, reps)
    if base != PROVEN:
        return base
    for runs in single_labels:
        alone = tally(runs)["REVERT"]
        if alone["runs"] < reps or alone["present"] != alone["runs"]:
            return SUPPORTED
    return PROVEN if len(single_labels) == 2 else SUPPORTED


def repeated_breaches(results: list[dict]) -> list[dict]:
    """Objectives broken in at least two runs. One noisy run alone does not count."""
    out = []
    for objective in OBJECTIVES:
        hits = sum(bool(present(objective, r)) for r in results)
        if hits >= 2:
            out.append({**objective, "runs": hits})
    return out


def attack_verdict(on_good: str, on_fix: str) -> str:
    """A check only counts as a catch if the last good revision passes it."""
    if on_good == "pass" and on_fix == "fail":
        return "caught"
    if on_good == "pass" and on_fix == "pass":
        return "survived"
    return "discarded"
