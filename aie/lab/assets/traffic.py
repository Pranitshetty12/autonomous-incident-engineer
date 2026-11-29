"""Seeded traffic. `record` makes a fixed script from a seed; `replay` runs it and measures.

Runs inside a sandbox next to the gateway. Prices are recomputed here from the contract, so a
wrong total is detected independently of the shop code.
"""
import asyncio
import json
import os
import random
import sys
import time
from decimal import ROUND_HALF_UP, Decimal

import httpx

GATEWAY = "http://gateway:8000"
HOT, EMPTY = (11, 12, 13), 7
CATEGORIES = ["books", "games", "garden", "kitchen", "music"]
RATES = {"USD": Decimal(1), "EUR": Decimal("0.92"), "JPY": Decimal("151.2")}
EXPONENT = {"USD": 2, "EUR": 2, "JPY": 0}
PERCENT = {None: 0, "SAVE10": 10, "SAVE15": 15}


def half_up(x):
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def price_cents(product_id):
    return 199 + (product_id * 37) % 9000


def expected_total(items, currency, coupon):
    unit = {p: half_up(Decimal(price_cents(p)) / 100 * RATES[currency] * 10 ** EXPONENT[currency]) for p, _ in items}
    subtotal = sum(unit[p] * q for p, q in items)
    return subtotal - half_up(Decimal(subtotal) * PERCENT[coupon] / 100)


def record(seed, coupon=None):
    rng = random.Random(seed)
    sessions = []
    for n in range(36):
        sessions.append({
            "id": f"s{seed}-{n}", "at": round(0.2 * n, 3), "category": rng.choice(CATEGORIES),
            "view": rng.randrange(20, 120), "items": [[p, rng.randrange(1, 4)] for p in rng.sample(range(20, 120), 2)],
            "currency": rng.choice(["USD", "EUR", "JPY"]), "coupon": rng.choice([None, "SAVE10", "SAVE15"]),
            "bad_coupon": (coupon or "WELCOME5") if n % 2 == 0 else None, "duplicate": n % 3 == 0})
    for burst, at in enumerate((1.0, 2.5, 4.0, 5.5, 7.0)):
        for n in range(10):
            sessions.append({"id": f"b{seed}-{burst}-{n}", "at": at, "pay_at": at + 1.2, "items": [[p, 1] for p in HOT], "currency": "USD",
                             "coupon": None, "category": None, "view": None, "bad_coupon": None, "duplicate": n < 4})
    return {"seed": seed, "sessions": sessions}


class Probe:
    def __init__(self, client):
        self.client = client
        self.samples = {}
        self.sold = {}
        self.totals = self.wrong = 0
        self.examples = []

    async def hit(self, route, method, path, **kw):
        started = time.perf_counter()
        try:
            r = await self.client.request(method, GATEWAY + path, **kw)
            status, body = r.status_code, (r.json() if r.status_code < 500 else None)
        except (httpx.HTTPError, ValueError):
            status, body = 599, None
        self.samples.setdefault(route, []).append((1000 * (time.perf_counter() - started), status))
        return status, body

    async def session(self, s, start):
        await asyncio.sleep(max(0, start + s["at"] - time.perf_counter()))
        cart, currency = s["id"], s["currency"]
        if s["category"]:
            await self.hit("list", "GET", "/api/products", params={"category": s["category"], "currency": currency})
            await self.hit("product", "GET", f"/api/products/{s['view']}", params={"currency": currency})
            await self.hit("product", "GET", f"/api/products/{EMPTY}", params={"currency": currency})
        for p, q in s["items"]:
            await self.hit("add", "POST", f"/api/carts/{cart}/items", json={"product_id": p, "qty": q})
        if s["category"]:
            for _ in range(3):
                await self.hit("cart", "GET", f"/api/carts/{cart}", params={"currency": currency})
        body = {"cart_id": cart, "currency": currency, "idempotency_key": f"o-{cart}"}
        if s["bad_coupon"]:
            await self.hit("checkout", "POST", "/api/checkout",
                           json={**body, "idempotency_key": f"x-{cart}", "coupon": s["bad_coupon"]})
        # Burst shoppers fill their carts first, then all press "pay" at the same moment.
        if s.get("pay_at"):
            await asyncio.sleep(max(0, start + s["pay_at"] - time.perf_counter()))
        send = {**body, "coupon": s["coupon"]}
        calls = [self.hit("checkout", "POST", "/api/checkout", json=send) for _ in range(2 if s["duplicate"] else 1)]
        paid = False
        for status, reply in await asyncio.gather(*calls):
            if status == 200 and reply and reply.get("status") == "paid":
                paid = True
                self.totals += 1
                want = expected_total(s["items"], currency, s["coupon"])
                if reply["total"] != want:
                    self.wrong += 1
                    if len(self.examples) < 3:
                        self.examples.append({"order": f"o-{cart}", "currency": currency, "coupon": s["coupon"],
                                              "items": s["items"], "expected": want, "got": reply["total"]})
        if paid:
            for p, q in s["items"]:
                self.sold[p] = self.sold.get(p, 0) + q


async def stock(client, product):
    for _ in range(3):
        try:
            r = await client.get(f"{GATEWAY}/api/products/{product}")
            if r.status_code == 200:
                return r.json()["stock"]
        except httpx.HTTPError:
            pass
    return None


async def wait_healthy(client, seconds=40):
    end = time.monotonic() + seconds
    for name in ("gateway", "catalog", "cart", "checkout", "payments"):
        while True:
            try:
                if (await client.get(f"http://{name}:8000/health", timeout=1)).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.monotonic() > end:
                return name
            await asyncio.sleep(0.1)
    return None


class HostNoise:
    """Is the machine too busy to measure? Looks only at this process, never at the shop.

    A task asks to wake every 20 ms. Waking late means the probe was starved of CPU, so latencies from
    this run say nothing about the shop. Fixed before any experiment and equal for every condition.
    """
    LIMIT_MS = 40.0

    def __init__(self):
        self.lags, self.task = [], asyncio.create_task(self.watch())

    async def watch(self):
        while True:
            due = time.perf_counter() + 0.02
            await asyncio.sleep(0.02)
            self.lags.append(1000 * (time.perf_counter() - due))

    def stop(self):
        self.task.cancel()
        lags = sorted(self.lags) or [0.0]
        return round(lags[int(0.99 * (len(lags) - 1))], 1)


def steady(rounds=40):
    """Wait, up to about 20 s, until a fixed piece of work runs at an even speed."""
    for _ in range(rounds):
        times = []
        for _ in range(7):
            started = time.perf_counter()
            sum(i * i for i in range(150_000))
            times.append(time.perf_counter() - started)
        times.sort()
        if times[-2] < 1.6 * times[0]:
            return True
        time.sleep(0.4)
    return False


async def replay(script):
    async with httpx.AsyncClient(timeout=6, limits=httpx.Limits(max_connections=300)) as client:
        missing = await wait_healthy(client)
        if missing:
            return {"healthy": False, "reason": f"{missing} did not become healthy"}
        # One quiet request per path so connection setup is not measured.
        await client.get(f"{GATEWAY}/api/products", params={"category": "books"})
        # Stock is read before traffic. If it cannot be read, drift is reported as not measured.
        before = {p: await stock(client, p) for p in HOT}
        probe = Probe(client)
        quiet = steady()
        noise = HostNoise()
        start = time.perf_counter()
        await asyncio.gather(*(probe.session(s, start) for s in script["sessions"]))
        lag = noise.stop()
        await asyncio.sleep(0.5)
        drift = None
        after = {p: await stock(client, p) for p in before}
        if None not in (*before.values(), *after.values()):
            drift = sum(abs((before[p] - after[p]) - probe.sold.get(p, 0)) for p in before)
        double = None
        try:
            double = (await client.get(f"{GATEWAY}/api/charges/summary")).json()["double_charged"]
        except (httpx.HTTPError, ValueError, KeyError):
            pass
    routes = {}
    for name, samples in probe.samples.items():
        times = sorted(t for t, _ in samples)
        routes[name] = {"n": len(samples), "errors": sum(s >= 500 for _, s in samples),
                        "p95_ms": round(times[int(0.95 * (len(times) - 1))], 1),
                        "p50_ms": round(times[len(times) // 2], 1)}
    if not quiet or lag > HostNoise.LIMIT_MS:
        return {"healthy": False, "reason": "host too busy to measure", "lag_p99_ms": lag, "routes": routes}
    return {"healthy": True, "lag_p99_ms": lag, "routes": routes, "stock_drift": drift, "double_charged": double,
            "wrong_total": probe.wrong / probe.totals if probe.totals else None,
            "orders": probe.totals, "examples": probe.examples,
            "seconds": round(time.perf_counter() - start, 1)}


if __name__ == "__main__":
    outcome = asyncio.run(replay(json.load(open(sys.argv[1]))))
    print("RESULT", os.environ["NONCE"], json.dumps(outcome), flush=True)
