"""Checkout: turns a cart into a paid order."""
import asyncio
import json

import httpx
from fastapi import HTTPException
from pydantic import BaseModel

from shop.common import CONFIG, call, db, log, make_app
from shop.money import discount

app = make_app()
COUPONS = {"SAVE10": 10, "SAVE15": 15}


class CheckoutRequest(BaseModel):
    cart_id: str
    currency: str
    idempotency_key: str
    coupon: str | None = None


async def pay(order_id: str, amount: int, currency: str):
    body = {"order_id": order_id, "amount": amount, "currency": currency,
            "idempotency_key": f"charge-{order_id}"}
    for attempt in range(CONFIG["payment_attempts"]):
        try:
            response = await call(app, "POST", "payments", "/charges", CONFIG["payment_timeout_s"], json=body)
            if response.status_code == 200:
                return
        except httpx.TimeoutException:
            pass
        log.info("payment attempt %s for order %s did not succeed", attempt + 1, order_id)
        await asyncio.sleep(CONFIG["payment_backoff_s"] * (attempt + 1))
    raise HTTPException(502, "payment failed")


def check_coupon(code: str | None) -> int:
    if not code:
        return 0
    if code not in COUPONS:
        log.warning("coupon not recognised: %s", code)
        raise HTTPException(422, "unknown coupon")
    return COUPONS[code]


async def claim_order(conn, body: CheckoutRequest) -> bool:
    """The insert is the claim: a duplicate submit loses."""
    claimed = await conn.fetchval(
        "INSERT INTO orders (id, cart_id, currency, status) VALUES ($1, $2, $3, 'pending') "
        "ON CONFLICT (id) DO NOTHING RETURNING id", body.idempotency_key, body.cart_id, body.currency)
    return claimed is not None


@app.post("/checkout")
async def checkout(body: CheckoutRequest):
    response = await call(app, "GET", "cart", f"/carts/{body.cart_id}", CONFIG["cart_timeout_s"],
                          params={"currency": body.currency})
    if response.status_code != 200:
        raise HTTPException(502, "cart unavailable")
    items = response.json()["items"]
    if not items:
        raise HTTPException(422, "cart is empty")
    order_id = body.idempotency_key
    lines = [{"product_id": i["product_id"], "qty": i["qty"]} for i in items]

    async with db(app) as conn:
        percent = check_coupon(body.coupon)
        if not await claim_order(conn, body):
            return {"order_id": order_id, "status": "duplicate"}

        reserved = await call(app, "POST", "catalog", "/stock/reserve", CONFIG["catalog_timeout_s"],
                              json={"items": lines})
        if reserved.status_code != 200:
            await conn.execute("UPDATE orders SET status = 'rejected' WHERE id = $1", order_id)
            raise HTTPException(reserved.status_code, "stock not reserved")

        subtotal = sum(i["unit_price"] * i["qty"] for i in items)
        total = subtotal - discount(subtotal, percent)
        try:
            await pay(order_id, total, body.currency)
        except HTTPException:
            await call(app, "POST", "catalog", "/stock/release", CONFIG["catalog_timeout_s"],
                       json={"items": lines})
            await conn.execute("UPDATE orders SET status = 'failed' WHERE id = $1", order_id)
            raise
        await conn.execute("UPDATE orders SET status = 'paid', total = $2, lines = $3 WHERE id = $1",
                           order_id, total, json.dumps(items))
    return {"order_id": order_id, "status": "paid", "total": total, "currency": body.currency}


@app.get("/orders/{order_id}")
async def order(order_id: str):
    async with db(app) as conn:
        row = await conn.fetchrow("SELECT id, status, total, currency FROM orders WHERE id = $1", order_id)
    if row is None:
        raise HTTPException(404, "unknown order")
    return dict(row)
