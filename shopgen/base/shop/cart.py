"""Cart: items per shopper."""
from pydantic import BaseModel

from shop.common import CONFIG, call, db, make_app, query

app = make_app()


class Item(BaseModel):
    product_id: int
    qty: int


@app.post("/carts/{cart_id}/items")
async def add_item(cart_id: str, item: Item):
    async with db(app) as conn:
        with query("add_item"):
            await conn.execute(
                "INSERT INTO cart_items (cart_id, product_id, qty) VALUES ($1, $2, $3)",
                cart_id, item.product_id, item.qty)
    return {"ok": True}


@app.get("/carts/{cart_id}")
async def get_cart(cart_id: str, currency: str = "USD"):
    async with db(app) as conn:
        with query("cart_items"):
            rows = await conn.fetch(
                "SELECT product_id, sum(qty)::int AS qty FROM cart_items WHERE cart_id = $1 "
                "GROUP BY product_id ORDER BY product_id", cart_id)
    if not rows:
        return {"items": []}
    ids = ",".join(str(r["product_id"]) for r in rows)
    response = await call(app, "GET", "catalog", "/prices", CONFIG["catalog_timeout_s"],
                          params={"ids": ids, "currency": currency})
    response.raise_for_status()
    prices = response.json()
    return {"items": [{"product_id": r["product_id"], "qty": r["qty"],
                       "unit_price": prices[str(r["product_id"])]} for r in rows]}
