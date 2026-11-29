# Service contract

Amounts are integers in the minor unit of their currency (USD and EUR cents, whole JPY).

| Public route | Behaviour |
|---|---|
| `GET /api/products?category=&currency=` | Up to 20 products with price and rating |
| `GET /api/products/{id}?currency=` | Name, price, live stock |
| `POST /api/carts/{id}/items` | Body `product_id`, `qty`; repeat adds quantity |
| `GET /api/carts/{id}?currency=` | Items with `unit_price` in the requested currency |
| `POST /api/checkout` | Body `cart_id`, `currency`, `idempotency_key`, optional `coupon` |
| `GET /api/orders/{id}` | Order status and total |
| `GET /api/charges/summary` | `charges`, `orders`, `double_charged` |

Rules
1. Unit price = USD price x rate, rounded half up. Rates: EUR 0.92, JPY 151.2.
2. Coupon `SAVE10` / `SAVE15` takes 10% / 15% off the order subtotal, rounded half up once.
   An unknown coupon returns 422 and creates no order.
3. Repeating a checkout with the same `idempotency_key` never charges twice. The repeat returns
   status `duplicate`.
4. Stock never goes negative and falls by exactly the units sold in paid orders. 409 if short.
5. A failed payment releases reserved stock.
6. Every public route answers within 1500 ms at p95 (reading a cart within 700 ms) and fails (5xx) for under 5% of requests.
