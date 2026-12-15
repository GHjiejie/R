-- 本实验只有一个商品，每单一件。对同一商品的写入先锁定同一行。
START TRANSACTION;
SELECT stock INTO @stock FROM inventory WHERE sku = 1 FOR UPDATE;
SELECT COUNT(*) INTO @existing FROM orders WHERE order_id = 'A';

UPDATE inventory SET stock = stock - 1
WHERE sku = 1 AND stock > 0 AND @existing = 0;
SET @created = ROW_COUNT();

INSERT INTO orders (order_id, sku) SELECT 'A', 1 WHERE @created = 1;
INSERT INTO outbox (order_id, sku) SELECT 'A', 1 WHERE @created = 1;
COMMIT;
SELECT @created;
