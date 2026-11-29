CREATE INDEX products_category ON products (category, id);
CREATE INDEX reviews_product ON reviews (product_id);
CREATE INDEX cart_items_cart ON cart_items (cart_id);
