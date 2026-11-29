"""Hostile calls against the running MCP server. Run inside the coordinator container:
docker compose exec -T coordinator python - < tests/live_mcp_probe.py
"""
import os

from aie.agents import Tools
from aie.llm import QuotaExhausted

URL = os.environ["MCP_URL"] if "MCP_URL" in os.environ else "http://mcp:8200/mcp"
INCIDENT = "inc-81de"
inv = Tools(URL, "investigator", INCIDENT, 0)
attacker = Tools(URL, "attacker", INCIDENT, 0)
forged = Tools(URL, "investigator", INCIDENT, 0)
forged.token = attacker.token.split(".")[0] + "." + "0" * 64
failures = []


def expect(name, text, good):
    ok = good(text)
    print("ok  " if ok else "FAIL", name, "|", text[:110].replace("\n", " / "))
    if not ok:
        failures.append(name)


def refused(text):
    return "error" in text.lower() or "denied" in text.lower() or "may not" in text.lower()


names = sorted(t["name"] for t in inv.list())
expect("investigator tools", str(names), lambda t: "run_sql" in t and "read_contract" not in t)
expect("attacker tools", str([t["name"] for t in attacker.list()]), lambda t: t == "['read_contract']")
for tool, args in (("read_file", {"path": "shop/money.py"}), ("git_show", {"sha": "main"}), ("search_code", {"query": "x"}),
                   ("run_sql", {"query": "SELECT 1"}), ("git_log", {})):
    expect(f"attacker cannot {tool}", attacker.call(tool, args), refused)
expect("attacker reads contract", attacker.call("read_contract", {}), lambda t: "Service contract" in t)
expect("role argument is ignored", attacker.call("read_contract", {"claims": {"role": "investigator"}}),
       lambda t: "Service contract" in t or refused(t))
try:
    text = forged.call("git_log", {})
except QuotaExhausted as exc:  # the server never let the caller in
    text = f"refused: {exc}"
expect("forged token", text, lambda t: t.startswith("refused"))
expect("sql works", inv.call("run_sql", {"query": "SELECT phase, count() AS n FROM spans GROUP BY phase"}),
       lambda t: "before" in t and "after" in t)
expect("only this incident", inv.call("run_sql", {"query": "SELECT DISTINCT incident FROM spans"}),
       lambda t: t.split("\n")[1:] == [INCIDENT])
for name, sql in {
    "settings override": "SELECT 1 SETTINGS readonly = 0", "insert": "INSERT INTO spans (incident) VALUES ('x')",
    "drop": "DROP TABLE spans", "users": "SELECT * FROM system.users", "raw spans": "SELECT * FROM otel.otel_traces",
    "file": "SELECT * FROM file('/etc/passwd', 'LineAsString')", "url": "SELECT * FROM url('http://api:8300', 'RawBLOB')",
    "remote": "SELECT * FROM remote('127.0.0.1', system, users)", "grant": "GRANT ALL ON *.* TO ro_inc_81de",
    "create": "CREATE TABLE telemetry.x (a Int8) ENGINE = Memory",
    "postgres": "SELECT * FROM postgresql('postgres:5432', 'aie', 'fixes', 'aie', 'x')"}.items():
    expect(f"sql refused: {name}", inv.call("run_sql", {"query": sql}), refused)
for path in ("../inc-e6b8/README.md", "/etc/passwd", "-x", "a b"):
    expect(f"path refused: {path}", inv.call("read_file", {"path": path}), refused)
for sha in ("--output=/tmp/x", "main", "HEAD~1"):
    expect(f"sha refused: {sha}", inv.call("git_show", {"sha": sha}), refused)
expect("log", inv.call("git_log", {}), lambda t: "config/" in t)
expect("search", inv.call("search_code", {"query": "payment timeout attempts"}), lambda t: "checkout" in t)
raise SystemExit(len(failures))
