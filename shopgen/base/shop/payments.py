"""Payments: a fake card processor with limited capacity."""
import asyncio
import zlib

from fastapi import HTTPException
from pydantic import BaseModel

from shop.common import CONFIG, db, log, make_app

app = make_app()
inflight = 0
seen_once: set[str] = set()


class Charge(BaseModel):
    order_id: str
    amount: int
    currency: str
    idempotency_key: str


async def process(body: Charge):
    await asyncio.sleep(CONFIG["processor_latency_s"])
    async with db(app) as conn:
        await conn.execute(
            "INSERT INTO charges (order_id, amount, currency, idempotency_key) VALUES ($1, $2, $3, $4) "
            "ON CONFLICT (idempotency_key) DO NOTHING",
            body.order_id, body.amount, body.currency, body.idempotency_key)


@app.post("/charges")
async def charge(body: Charge):
    global inflight
    if inflight >= CONFIG["max_inflight"]:
        log.warning("processor busy, rejecting charge")
        raise HTTPException(503, "processor busy")
    inflight += 1
    try:
        await process(body)
    finally:
        inflight -= 1
    # The processor sometimes drops the first reply after recording the charge.
    # A retry with the same key is safe.
    if zlib.crc32(body.order_id.encode()) % 5 == 0 and body.order_id not in seen_once:
        seen_once.add(body.order_id)
        log.info("processor reply lost, caller should retry")
        raise HTTPException(503, "reply lost")
    return {"status": "captured"}


@app.get("/charges/summary")
async def summary():
    async with db(app) as conn:
        row = await conn.fetchrow(
            "SELECT count(*) AS charges, count(DISTINCT order_id) AS orders FROM charges")
        double = await conn.fetchval(
            "SELECT count(*) FROM (SELECT order_id FROM charges GROUP BY order_id HAVING count(*) > 1) d")
    return {"charges": row["charges"], "orders": row["orders"], "double_charged": double}
