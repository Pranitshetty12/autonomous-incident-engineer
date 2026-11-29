"""One command to start everything: python start.py"""
import secrets
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent
ENV = ROOT / ".env"
text = ENV.read_text() if ENV.exists() else ""
have = {line.split("=", 1)[0] for line in text.splitlines() if "=" in line}
for name in ("POSTGRES_PASSWORD", "CLICKHOUSE_PASSWORD", "MCP_SIGNING_KEY", "MCP_DB_PASSWORD", "APPROVAL_TOKEN"):
    if name not in have:
        text += f"{name}={secrets.token_hex(24)}\n"
if "GEMINI_API_KEY" not in have:
    text += "# Paste your key from https://aistudio.google.com/apikey\nGEMINI_API_KEY=\n"
ENV.write_text(text)
code = subprocess.run(["docker", "compose", "up", "-d", "--build"], cwd=ROOT).returncode
if code == 0:
    print("\nDashboard: http://localhost:8300")
    print("To approve or reject a fix you need APPROVAL_TOKEN from the .env file.")
    if not any(x.startswith("GEMINI_API_KEY=") and len(x) > 20 for x in text.splitlines()):
        print("No GEMINI_API_KEY in .env yet: the lab works, agents will wait.")
raise SystemExit(code)
