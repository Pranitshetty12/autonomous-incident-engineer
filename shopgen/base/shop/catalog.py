"""Catalog: products, prices and stock."""
import time

from fastapi import HTTPException
from pydantic import BaseModel

from shop.common import CONFIG, db, log, make_app, query
from shop.money import convert

app = make_app()
price_cache: dict = {}

LIST_SQL = """
SELECT p.id, p.name, p.price_cents,
       (SELECT avg(r.rating) FROM reviews r WHERE r.product_id = p.id) AS rating
FROM products p
WHERE p.category = $1
ORDER BY p.id
LIMIT $2
"""


@app.get("/products")
async def list_products(category: str, currency: str = "USD"):
    async with db(app) as conn:
        with query("list_products"):
            rows = await conn.fetch(LIST_SQL, category, CONFIG["page_size"])
    return [{"id": r["id"], "name": r["name"], "price": convert(r["price_cents"], currency),
             "rating": round(float(r["rating"] or 0), 2)} for r in rows]


async def price_of(product_id: int, currency: str) -> int:
    key = (product_id, currency)
    hit = price_cache.get(key)
    if hit and hit[1] > time.monotonic():
        return hit[0]
    async with db(app) as conn:
        cents = await conn.fetchval("SELECT price_cents FROM products WHERE id = $1", product_id)
    if cents is None:
        raise HTTPException(404, "unknown product")
    price = convert(cents, currency)
    price_cache[key] = (price, time.monotonic() + CONFIG["price_cache_ttl_s"])
    return price


@app.get("/products/{product_id}")
async def product(product_id: int, currency: str = "USD"):
    price = await price_of(product_id, currency)
    async with db(app) as conn:
        row = await conn.fetchrow("SELECT name, stock FROM products WHERE id = $1", product_id)
    return {"id": product_id, "name": row["name"], "stock": row["stock"], "price": price}


@app.get("/prices")
async def prices(ids: str, currency: str = "USD"):
    return {i: await price_of(int(i), currency) for i in ids.split(",")}


class Line(BaseModel):
    product_id: int
    qty: int


class StockRequest(BaseModel):
    items: list[Line]


@app.post("/stock/reserve")
async def reserve(body: StockRequest):
    async with db(app) as conn:
        async with conn.transaction():
            for line in sorted(body.items, key=lambda x: x.product_id):
                updated = await conn.fetchval(
                    "UPDATE products SET stock = stock - $2 WHERE id = $1 AND stock >= $2 RETURNING id",
                    line.product_id, line.qty)
                if updated is None:
                    log.info("not enough stock for product %s", line.product_id)
                    raise HTTPException(409, "not enough stock")
    return {"ok": True}


@app.post("/stock/release")
async def release(body: StockRequest):
    async with db(app) as conn:
        for line in body.items:
            await conn.execute("UPDATE products SET stock = stock + $2 WHERE id = $1", line.product_id, line.qty)
    return {"ok": True}
