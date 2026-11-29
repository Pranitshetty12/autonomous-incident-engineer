"""Model access with hard limits. One real provider (Gemini REST) and one fake for automated tests."""
import os
import re
import time

import httpx

# Paid list price per million tokens (input, output), read 2026-11-29 from Google's pricing page.
# The free tier bills nothing; cost is reported as what the same tokens would cost on the paid tier.
PRICES = {"gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.8-flash": (0.75, 3.75),
          "gemini-3.6-flash": (0.75, 3.75), "gemini-3.1-flash-lite": (0.25, 1.50)}


class BudgetExceeded(RuntimeError):
    pass


class QuotaExhausted(RuntimeError):
    """The provider refuses more calls for now. The investigation pauses and resumes later."""


class Budget:
    def __init__(self, dollars=0.10, tokens=400_000, calls=60, seconds=4 * 3600, spent=None, clock=time.monotonic):
        self.limits = {"dollars": dollars, "tokens": tokens, "calls": calls}
        self.spent = spent or {"dollars": 0.0, "tokens": 0, "calls": 0}
        self.clock, self.deadline = clock, clock() + seconds

    def check(self):
        for name, limit in self.limits.items():
            if self.spent[name] >= limit:
                raise BudgetExceeded(f"{name} limit of {limit} reached")
        if self.clock() > self.deadline:
            raise BudgetExceeded("time limit reached")

    def add(self, dollars, tokens):
        self.spent["dollars"] += dollars
        self.spent["tokens"] += tokens
        self.spent["calls"] += 1


class Gemini:
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
    real = True

    def __init__(self, key=None, model=None, rpm=None, client=None, sleep=time.sleep):
        self.key = (key or os.environ["GEMINI_API_KEY"]).strip()
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        if self.model not in PRICES:
            raise ValueError(f"no price known for {self.model}, so the dollar limit cannot be enforced")
        self.gap = 60 / float(rpm or os.environ.get("LLM_RPM", "8"))
        self.client = client or httpx.Client(timeout=120)
        self.sleep, self.last = sleep, 0.0

    def cost(self, tokens_in, tokens_out) -> float:
        price = PRICES[self.model]
        return (tokens_in * price[0] + tokens_out * price[1]) / 1e6

    def generate(self, system: str, contents: list, tools: list) -> dict:
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                "tools": [{"functionDeclarations": tools}],
                "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
                "generationConfig": {"maxOutputTokens": 8192}}
        for attempt in range(6):
            self.sleep(max(0.0, self.last + self.gap - time.monotonic()))
            self.last = time.monotonic()
            try:
                r = self.client.post(self.URL.format(self.model), json=body, headers={"x-goog-api-key": self.key})
            except httpx.TransportError:
                self.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200:
                data = r.json()
                usage = data.get("usageMetadata", {})
                tokens_in = usage.get("promptTokenCount", 0)
                tokens_out = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
                candidate = (data.get("candidates") or [{}])[0]
                # The model turn is stored and echoed unchanged: thought signatures must survive.
                content = candidate.get("content") or {}
                if not content.get("parts"):
                    content = {"role": "model", "parts": [{"text": "(no answer)"}]}
                return {"content": content, "tokens_in": tokens_in, "tokens_out": tokens_out,
                        "cost": self.cost(tokens_in, tokens_out)}
            if r.status_code == 429:
                if "PerDay" in r.text:
                    raise QuotaExhausted("daily free-tier quota is used up")
                wait = re.search(r'"retryDelay":\s*"(\d+)', r.text)
                self.sleep(min(90, int(wait.group(1)) + 1 if wait else 20 * (attempt + 1)))
            elif r.status_code >= 500:
                self.sleep(5 * (attempt + 1))
            else:
                # A bad key or refused request needs a person. Pausing keeps it from looking like a wrong answer.
                raise QuotaExhausted(f"model call refused with {r.status_code}: {r.text[:200]}")
        raise QuotaExhausted("model stayed unavailable after retries")


class FakeLLM:
    """Scripted replies for automated tests. Never used for reported results."""
    real, model = False, "fake"

    def __init__(self, script):
        self.script, self.calls = script, []

    def generate(self, system, contents, tools):
        self.calls.append({"system": system, "contents": contents, "tools": [t["name"] for t in tools]})
        name, args = self.script(system, contents, tools)
        return {"content": {"role": "model", "parts": [{"functionCall": {"name": name, "args": args}}]},
                "tokens_in": 100, "tokens_out": 20, "cost": 0.0001}
