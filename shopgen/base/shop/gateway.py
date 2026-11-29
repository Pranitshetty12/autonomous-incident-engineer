"""Gateway: the only public entry point."""
import asyncio

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, Response

from shop.common import CONFIG, call, log, make_app

app = make_app(database=False)

ROUTES = {
    "products": ("catalog", "/products"),
    "carts": ("cart", "/carts"),
    "checkout": ("checkout", "/checkout"),
    "orders": ("checkout", "/orders"),
    "charges": ("payments", "/charges"),
}


@app.api_route("/api/{name}", methods=["GET", "POST"])
@app.api_route("/api/{name}/{rest:path}", methods=["GET", "POST"])
async def proxy(name: str, request: Request, rest: str = ""):
    if name not in ROUTES:
        return JSONResponse({"detail": "not found"}, 404)
    service, prefix = ROUTES[name]
    path = prefix + (f"/{rest}" if rest else "")
    body = await request.body()
    attempts = CONFIG["get_attempts"] if request.method == "GET" else 1
    for attempt in range(attempts):
        last = attempt == attempts - 1
        try:
            upstream = await call(app, request.method, service, path, CONFIG["timeouts_s"][service],
                                  params=dict(request.query_params), content=body)
            if upstream.status_code < 500 or last:
                return Response(upstream.content, upstream.status_code, media_type="application/json")
        except httpx.TimeoutException:
            if last:
                return JSONResponse({"detail": "upstream timeout"}, 504)
        except httpx.HTTPError as exc:
            log.error("upstream %s unreachable: %s", service, type(exc).__name__)
            if last:
                return JSONResponse({"detail": "upstream unreachable"}, 502)
        await asyncio.sleep(CONFIG["retry_backoff_s"])
