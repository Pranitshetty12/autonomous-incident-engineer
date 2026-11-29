CREATE TABLE products (
    id int PRIMARY KEY, name text NOT NULL, category text NOT NULL,
    price_cents int NOT NULL, stock int NOT NULL
);
CREATE TABLE reviews (id bigserial PRIMARY KEY, product_id int NOT NULL, rating int NOT NULL, body text);
CREATE TABLE cart_items (id bigserial PRIMARY KEY, cart_id text NOT NULL, product_id int NOT NULL, qty int NOT NULL);
CREATE TABLE orders (
    id text PRIMARY KEY, cart_id text NOT NULL, currency text NOT NULL,
    status text NOT NULL, total int, lines text, created_at timestamptz DEFAULT now()
);
CREATE TABLE charges (
    id bigserial PRIMARY KEY, order_id text NOT NULL, amount int NOT NULL,
    currency text NOT NULL, idempotency_key text NOT NULL UNIQUE
);
