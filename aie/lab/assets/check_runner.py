"""Run attacker-written checks. Each runs in its own process; only this parent reports results."""
import asyncio
import json
import subprocess
import sys

import httpx
from traffic import GATEWAY, wait_healthy

HARNESS = """
import asyncio, sys, httpx
ns = {}
exec(compile(sys.stdin.read(), "check", "exec"), ns)
async def main():
    async with httpx.AsyncClient(base_url="%s", timeout=8) as client:
        await ns["check"](client)
asyncio.run(main())
""" % GATEWAY


def one(check):
    try:
        out = subprocess.run([sys.executable, "-c", HARNESS], input=check["code"], capture_output=True, text=True,
                             timeout=25)
        lines = out.stderr.strip().splitlines()
        # Only an AssertionError is a finding. Any other crash means the check itself is faulty.
        kind = "pass" if out.returncode == 0 else "fail" if lines and lines[-1].startswith("AssertionError") else "broken"
        return {"name": check["name"], "outcome": kind, "detail": "\n".join(lines[-3:])[-400:]}
    except subprocess.TimeoutExpired:
        return {"name": check["name"], "outcome": "broken", "detail": "time limit"}


async def main():
    async with httpx.AsyncClient() as client:
        missing = await wait_healthy(client)
    if missing:
        return {"healthy": False, "reason": f"{missing} did not become healthy"}
    return {"healthy": True, "checks": [one(c) for c in json.load(open(sys.argv[1]))]}


print("RESULT " + json.dumps(asyncio.run(main())), flush=True)
