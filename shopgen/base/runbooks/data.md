# Wrong amounts, stock or charges

1. Wrong totals: compare one order with the contract rules by hand, per currency and per coupon.
   If only one currency is wrong, look at conversion, rounding and caching.
2. Stock does not match units sold: look for read-then-write updates in stock code.
3. More than one charge per order: check that each retry and each duplicate submit reuses one key.
