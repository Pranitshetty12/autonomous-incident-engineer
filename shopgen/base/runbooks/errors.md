# Failed requests

1. 504 from the gateway: an upstream was slower than `timeouts_s`. Is the limit or the upstream wrong?
2. 503 from payments: the processor is over `max_inflight`, or a reply was lost. Lost replies are
   normal and safe because the retry reuses the idempotency key.
3. Many `payment attempt` messages per order: compare attempts, timeout and backoff settings. Short
   timeouts with many attempts multiply load.
4. 502 from checkout: payment retries were used up or the cart was unreachable.
