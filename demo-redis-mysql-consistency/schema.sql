CREATE TABLE inventory (
    sku INT PRIMARY KEY,
    stock INT UNSIGNED NOT NULL
) ENGINE = InnoDB;

CREATE TABLE orders (
    order_id VARCHAR(32) PRIMARY KEY,
    sku INT NOT NULL
) ENGINE = InnoDB;

CREATE TABLE outbox (
    order_id VARCHAR(32) PRIMARY KEY,
    sku INT NOT NULL,
    delivered BOOLEAN NOT NULL DEFAULT FALSE
) ENGINE = InnoDB;

INSERT INTO inventory (sku, stock) VALUES (1, 2);
