INSERT INTO products SELECT g, 'Product ' || g, (ARRAY['books','games','garden','kitchen','music'])[1 + g % 5],
  199 + (g * 37) % 9000, CASE WHEN g = 7 THEN 0 ELSE 100000 END FROM generate_series(1, 2000) g;
INSERT INTO reviews (product_id, rating, body) SELECT 1 + g % 2000, 1 + g % 5, 'fine' FROM generate_series(1, 600000) g;
INSERT INTO cart_items (cart_id, product_id, qty) SELECT 'old-' || (g / 3), 1 + g % 2000, 1 FROM generate_series(1, 1000000) g;
INSERT INTO orders (id, cart_id, currency, status, total) SELECT 'old-' || g, 'old-' || g, 'USD', 'paid', 100 FROM generate_series(1, 20000) g;
