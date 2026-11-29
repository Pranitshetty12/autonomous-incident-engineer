# Slow requests

1. Compare span durations by service before and after the deploy. Find the deepest slow span.
2. Slow `db.acquire`: connections are held too long, leaked, or the pool is too small. Compare the
   number of waiting requests with `pool_max`.
3. Slow `db.*` query: check the query text and which index it needs. Check migrations.
4. Slow `call <service>` while the callee span is fast: look for queueing in the callee event loop,
   for example blocking work inside async code.
5. Latency that grows over time under steady traffic suggests a leak.
