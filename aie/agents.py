"""Agent loop: one model, separate context and tools per role. Every model turn and tool result is
stored, so a restarted coordinator replays them instead of paying for them again."""
import asyncio
import os
import time

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from aie import db, security
from aie.db import Jsonb, clean
from aie.llm import BudgetExceeded, QuotaExhausted
from aie.prompts import PROMPTS, SUBMIT, problem, simple_schema

CALLS_PER_TURN = 4


class AgentFailed(RuntimeError):
    pass


class Tools:
    """MCP client for one role. The token is held here and never shown to the model."""

    def __init__(self, url, role, incident, investigation):
        self.url, self.token = url, security.issue(role, incident, investigation)

    def _with(self, action):
        """Run one exchange. If the tool server stays unreachable the case pauses; that is not a wrong answer."""
        for attempt in range(4):
            try:
                return asyncio.run(self._once(action))
            except Exception as exc:
                last = exc
                time.sleep(2 * attempt)
        raise QuotaExhausted(f"tool server unavailable: {type(last).__name__}")

    async def _once(self, action):
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {self.token}"}, timeout=60) as http:
            async with Client(streamable_http_client(self.url, http_client=http)) as client:
                return await action(client)

    def list(self) -> list[dict]:
        async def action(client):
            return (await client.list_tools()).tools
        return [{"name": t.name, "description": t.description, "parameters": simple_schema(t.input_schema)}
                for t in self._with(action)]

    def call(self, name, args) -> str:
        async def action(client):
            return await client.call_tool(name, args)
        return "\n".join(getattr(c, "text", "") for c in self._with(action).content)[:7000]


class Session:
    """What one investigation's agents share: model, budget and the stored event log."""

    def __init__(self, conn, investigation: dict, llm, budget, tools_factory):
        self.conn, self.inv, self.llm, self.budget = conn, investigation, llm, budget
        self.tools_factory, self.tick = tools_factory, lambda: None

    def events(self, step):
        rows = self.conn.execute("SELECT seq, payload FROM agent_events WHERE investigation_id = %s AND step = %s",
                                 (self.inv["id"], step)).fetchall()
        return {r["seq"]: r["payload"] for r in rows}

    def store(self, step, seq, kind, payload):
        self.conn.execute("INSERT INTO agent_events (investigation_id, step, seq, kind, payload) "
                          "VALUES (%s, %s, %s, %s, %s)", (self.inv["id"], step, seq, kind, Jsonb(clean(payload))))

    def check_total(self):
        """Hard limit over every investigation ever run against this database."""
        limit = float(os.environ.get("TOTAL_USD", "5"))
        spent = self.conn.execute("SELECT coalesce(sum(cost_usd), 0) AS s FROM investigations").fetchone()["s"]
        if float(spent) >= limit:
            raise BudgetExceeded(f"total limit of ${limit} reached")

    def ask(self, step, seq, system, contents, tools):
        self.budget.check()
        self.check_total()
        reply = self.llm.generate(system, contents, tools)
        self.budget.add(reply["cost"], reply["tokens_in"] + reply["tokens_out"])
        with self.conn.transaction():
            self.store(step, seq, "model", reply["content"])
            self.conn.execute(
                "UPDATE investigations SET tokens_in = tokens_in + %s, tokens_out = tokens_out + %s, "
                "cost_usd = cost_usd + %s, llm_calls = llm_calls + 1 WHERE id = %s",
                (reply["tokens_in"], reply["tokens_out"], reply["cost"], self.inv["id"]))
        self.tick()
        return reply["content"]

    def run(self, step: str, role: str, task: str, *, check=lambda out: None, extra_tools=None, max_turns=14) -> dict:
        """Loop of model turn and tool results until a valid submit. `check` returns an error text or None."""
        tools = self.tools_factory(role, self.inv["incident_id"], self.inv["id"])
        extra_tools = extra_tools or {}
        offered = tools.list() + [t["spec"] for t in extra_tools.values()]
        names = {t["name"] for t in offered}
        submit = {"name": "submit", "description": "Give your final answer.", "parameters": SUBMIT[role]}
        contents = [{"role": "user", "parts": [{"text": task}]}]
        stored, seq = self.events(step), 0
        for turn in range(max_turns):
            final = turn == max_turns - 1
            content = stored.get(seq) or self.ask(
                step, seq, PROMPTS[role], contents, [submit] if final else offered + [submit])
            seq += 1
            contents.append(content)
            calls = [p["functionCall"] for p in content.get("parts", []) if "functionCall" in p]
            if not calls:
                contents.append({"role": "user", "parts": [{"text": "Call a tool or submit."}]})
                continue
            parts = []
            for number, call in enumerate(calls):
                name, args = call["name"], call.get("args") or {}
                if number >= CALLS_PER_TURN:
                    text = f"skipped: at most {CALLS_PER_TURN} calls per turn"
                elif name == "submit":
                    bad = problem(args, SUBMIT[role]) or check(args)
                    if not bad:
                        return args
                    text = f"rejected: {bad}"
                else:
                    if seq not in stored:
                        stored[seq] = {"name": name, "args": args, "text": self.use(
                            tools, role, names, extra_tools, name, args)}
                        self.store(step, seq, "tool", stored[seq])
                    text = stored[seq]["text"]
                    seq += 1
                response = {"name": name, "response": {"output": text}}
                if call.get("id"):
                    response["id"] = call["id"]
                parts.append({"functionResponse": response})
            contents.append({"role": "user", "parts": parts})
        raise AgentFailed(f"{role} gave no valid answer in {max_turns} turns")

    def use(self, tools, role, names, extra_tools, name, args) -> str:
        if name in extra_tools:
            return extra_tools[name]["run"](args)
        if name in names:
            return tools.call(name, args)
        db.audit(self.conn, "agent", f"tool:{name}", role=role, incident=self.inv["incident_id"],
                 investigation=self.inv["id"], allowed=False, reason="not offered to this role")
        return "error: no such tool for your role"
