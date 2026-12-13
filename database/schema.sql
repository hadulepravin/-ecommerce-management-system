CREATE DATABASE IF NOT EXISTS ecommerce_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

USE ecommerce_db;

SET NAMES utf8mb4;

-- Drop dependent tables first so the script can be rerun safely.
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS cart_items;
DROP TABLE IF EXISTS cart;
DROP TABLE IF EXISTS product_sizes;
DROP TABLE IF EXISTS product_colors;
DROP TABLE IF EXISTS product_images;
DROP TABLE IF EXISTS addresses;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS users;

-- users: customer and administrator accounts; referenced by addresses, carts, and orders.
CREATE TABLE users (
    user_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(254) NOT NULL,
    phone VARCHAR(30) NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(16) NOT NULL DEFAULT 'customer',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT chk_users_role CHECK (role IN ('customer', 'admin'))
) ENGINE=InnoDB;

-- categories: product groupings referenced by products.
CREATE TABLE categories (
    category_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_name VARCHAR(80) NOT NULL,
    description VARCHAR(500) NULL,
    PRIMARY KEY (category_id),
    CONSTRAINT uq_categories_name UNIQUE (category_name)
) ENGINE=InnoDB;

-- products: catalog items assigned to a shoe category and a Men/Women/Kids/Unisex collection.
CREATE TABLE products (
    product_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_id BIGINT UNSIGNED NOT NULL,
    product_name VARCHAR(160) NOT NULL,
    brand VARCHAR(80) NULL,
    audience VARCHAR(20) NOT NULL DEFAULT 'Unisex',
    sku VARCHAR(64) NOT NULL,
    description TEXT NULL,
    price DECIMAL(10, 2) NOT NULL,
    stock_quantity INT UNSIGNED NOT NULL DEFAULT 0,
    image_url VARCHAR(2048) NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (product_id),
    CONSTRAINT uq_products_sku UNIQUE (sku),
    CONSTRAINT chk_products_price CHECK (price >= 0),
    CONSTRAINT chk_products_audience
        CHECK (audience IN ('Men', 'Women', 'Kids', 'Unisex')),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id)
        REFERENCES categories (category_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    INDEX idx_products_category_active (category_id, is_active),
    INDEX idx_products_audience_active (audience, is_active),
    INDEX idx_products_name (product_name)
) ENGINE=InnoDB;

-- A product has one cover image and can have additional gallery images.
CREATE TABLE product_images (
    product_image_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    image_url VARCHAR(2048) NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    sort_order SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (product_image_id),
    CONSTRAINT fk_product_images_product FOREIGN KEY (product_id)
        REFERENCES products (product_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    INDEX idx_product_images_order (product_id, sort_order, product_image_id)
) ENGINE=InnoDB;

-- Product colors and sizes are selectable options; inventory remains on products.
CREATE TABLE product_colors (
    product_color_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    color_name VARCHAR(50) NOT NULL,
    color_code CHAR(7) NOT NULL,
    PRIMARY KEY (product_color_id),
    CONSTRAINT uq_product_colors_name UNIQUE (product_id, color_name),
    CONSTRAINT fk_product_colors_product FOREIGN KEY (product_id)
        REFERENCES products (product_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE product_sizes (
    product_size_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    size_label VARCHAR(20) NOT NULL,
    PRIMARY KEY (product_size_id),
    CONSTRAINT uq_product_sizes_label UNIQUE (product_id, size_label),
    CONSTRAINT fk_product_sizes_product FOREIGN KEY (product_id)
        REFERENCES products (product_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- addresses: saved delivery addresses owned by a user; orders reference a delivery address.
CREATE TABLE addresses (
    address_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    phone VARCHAR(24) NOT NULL,
    address_line VARCHAR(255) NOT NULL,
    city VARCHAR(100) NOT NULL,
    state VARCHAR(100) NOT NULL,
    pincode VARCHAR(16) NOT NULL,
    PRIMARY KEY (address_id),
    CONSTRAINT fk_addresses_user FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    INDEX idx_addresses_user (user_id)
) ENGINE=InnoDB;

-- cart: one current cart per user; cart items are stored separately.
CREATE TABLE cart (
    cart_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (cart_id),
    CONSTRAINT uq_cart_user UNIQUE (user_id),
    CONSTRAINT fk_cart_user FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE=InnoDB;

-- cart_items: products and selected options; duplicate lines merge by product/color/size.
CREATE TABLE cart_items (
    cart_item_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    cart_id BIGINT UNSIGNED NOT NULL,
    product_id BIGINT UNSIGNED NOT NULL,
    quantity INT UNSIGNED NOT NULL,
    selected_color VARCHAR(50) NOT NULL DEFAULT '',
    selected_color_code CHAR(7) NOT NULL DEFAULT '',
    selected_size VARCHAR(20) NOT NULL DEFAULT '',
    PRIMARY KEY (cart_item_id),
    CONSTRAINT uq_cart_items_product_options
        UNIQUE (cart_id, product_id, selected_color, selected_size),
    CONSTRAINT chk_cart_items_quantity CHECK (quantity > 0),
    CONSTRAINT fk_cart_items_cart FOREIGN KEY (cart_id)
        REFERENCES cart (cart_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_cart_items_product FOREIGN KEY (product_id)
        REFERENCES products (product_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    INDEX idx_cart_items_product (product_id)
) ENGINE=InnoDB;

-- orders: customer purchases with a chosen delivery address and current fulfillment status.
CREATE TABLE orders (
    order_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    address_id BIGINT UNSIGNED NOT NULL,
    total_amount DECIMAL(10, 2) NOT NULL,
    order_status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (order_id),
    CONSTRAINT chk_orders_total CHECK (total_amount >= 0),
    CONSTRAINT chk_orders_status CHECK (
        order_status IN ('PENDING', 'CONFIRMED', 'SHIPPED', 'DELIVERED', 'CANCELLED')
    ),
    CONSTRAINT fk_orders_user FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_orders_address FOREIGN KEY (address_id)
        REFERENCES addresses (address_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    INDEX idx_orders_user_created (user_id, created_at),
    INDEX idx_orders_status_created (order_status, created_at),
    INDEX idx_orders_address (address_id)
) ENGINE=InnoDB;

-- order_items: immutable product, price, color, and size snapshots for each order line.
CREATE TABLE order_items (
    order_item_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    product_id BIGINT UNSIGNED NOT NULL,
    product_name_snapshot VARCHAR(160) NOT NULL,
    product_color_snapshot VARCHAR(50) NULL,
    product_color_code_snapshot CHAR(7) NULL,
    product_size_snapshot VARCHAR(20) NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    quantity INT UNSIGNED NOT NULL,
    line_total DECIMAL(10, 2) NOT NULL,
    PRIMARY KEY (order_item_id),
    CONSTRAINT chk_order_items_unit_price CHECK (unit_price >= 0),
    CONSTRAINT chk_order_items_quantity CHECK (quantity > 0),
    CONSTRAINT chk_order_items_line_total CHECK (
        line_total >= 0 AND line_total = unit_price * quantity
    ),
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_order_items_product FOREIGN KEY (product_id)
        REFERENCES products (product_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    INDEX idx_order_items_product (product_id)
) ENGINE=InnoDB;

-- payments: one payment record per order, with the demo UPI or cash-on-delivery outcome.
CREATE TABLE payments (
    payment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    payment_method VARCHAR(16) NOT NULL,
    payment_status VARCHAR(16) NOT NULL,
    transaction_reference VARCHAR(100) NULL,
    amount DECIMAL(10, 2) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (payment_id),
    CONSTRAINT uq_payments_order UNIQUE (order_id),
    CONSTRAINT chk_payments_method CHECK (payment_method IN ('DEMO_UPI', 'COD')),
    CONSTRAINT chk_payments_status CHECK (payment_status IN ('PAID', 'PENDING')),
    CONSTRAINT chk_payments_amount CHECK (amount >= 0),
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    INDEX idx_payments_status_created (payment_status, created_at)
) ENGINE=InnoDB;

-- Seed users use password hashes generated by Werkzeug; no plaintext passwords are stored.
INSERT INTO users (user_id, full_name, email, password_hash, role) VALUES
(1, 'Avery Morgan', 'avery.morgan@example.test', 'scrypt:32768:8:1$m6bGwNsKEskG25o7$23505ccf65bd566ab0d741c68c6d3e19af4095bd474cfc14931c4c9f3ebacbee48acbfa4e345e93799d343f7f3552d4da76e3917704f0a0baa8ab283018bf5e8', 'customer'),
(2, 'Jordan Lee', 'jordan.lee@example.test', 'scrypt:32768:8:1$m6bGwNsKEskG25o7$23505ccf65bd566ab0d741c68c6d3e19af4095bd474cfc14931c4c9f3ebacbee48acbfa4e345e93799d343f7f3552d4da76e3917704f0a0baa8ab283018bf5e8', 'customer'),
(3, 'Samira Patel', 'samira.patel@example.test', 'scrypt:32768:8:1$m6bGwNsKEskG25o7$23505ccf65bd566ab0d741c68c6d3e19af4095bd474cfc14931c4c9f3ebacbee48acbfa4e345e93799d343f7f3552d4da76e3917704f0a0baa8ab283018bf5e8', 'customer'),
(4, 'Elliot Chen', 'elliot.chen@example.test', 'scrypt:32768:8:1$m6bGwNsKEskG25o7$23505ccf65bd566ab0d741c68c6d3e19af4095bd474cfc14931c4c9f3ebacbee48acbfa4e345e93799d343f7f3552d4da76e3917704f0a0baa8ab283018bf5e8', 'customer'),
(5, 'Riley Brooks', 'riley.brooks@example.test', 'scrypt:32768:8:1$m6bGwNsKEskG25o7$23505ccf65bd566ab0d741c68c6d3e19af4095bd474cfc14931c4c9f3ebacbee48acbfa4e345e93799d343f7f3552d4da76e3917704f0a0baa8ab283018bf5e8', 'customer'),
(6, 'Store Administrator', 'admin@example.test', 'scrypt:32768:8:1$DbLPTiIGFO0GyM2p$d64b27997d27a6947798d285114bfc77b3d9667820ce32128aaca8118949587e976fc5ec9d266035d7831ade5fc022b01663d1c4ea3ac19cd522c4826cfd4bd8', 'admin');

-- Five distinct departments for the product catalog.
INSERT INTO categories (category_id, category_name, description) VALUES
(1, 'Footwear', 'Everyday and outdoor shoes made for long-lasting comfort.'),
(2, 'Apparel', 'Versatile layers and essentials in comfortable natural fibers.'),
(3, 'Accessories', 'Small everyday accessories with considered materials.'),
(4, 'Bags', 'Reusable carry goods for commuting and daily errands.'),
(5, 'Care', 'Simple products for cleaning and maintaining everyday essentials.');

-- Products span all seeded categories and use unique inventory SKUs.
INSERT INTO products
    (product_id, category_id, product_name, brand, audience, sku, description, price, stock_quantity, image_url, is_active)
VALUES
(1, 1, 'Everyday Wool Runner', 'Nike', 'Men', 'FW-ER-001', 'A lightweight knit shoe for daily walks and commutes.', 89.00, 42, NULL, TRUE),
(2, 1, 'Trail Knit Runner', 'Adidas', 'Men', 'FW-TK-002', 'A supportive knit shoe with a grippy sole for light trails.', 109.00, 18, NULL, TRUE),
(3, 2, 'Organic Cotton Tee', NULL, 'Unisex', 'AP-OC-003', 'A soft, breathable everyday cotton T-shirt.', 38.00, 65, NULL, TRUE),
(4, 2, 'Merino Crew Sweater', NULL, 'Women', 'AP-MC-004', 'A warm, clean-lined crew sweater for cooler days.', 118.00, 24, NULL, TRUE),
(5, 4, 'Recycled Crossbody Bag', NULL, 'Women', 'BG-RC-005', 'A compact hands-free bag made with recycled fabric.', 64.00, 31, NULL, TRUE),
(6, 3, 'Merino Crew Socks', NULL, 'Unisex', 'AC-MS-006', 'Cushioned merino-blend socks for everyday wear.', 16.00, 90, NULL, TRUE),
(7, 4, 'Everyday Canvas Tote', NULL, 'Unisex', 'BG-CT-007', 'A sturdy reusable tote for shopping and daily carry.', 28.00, 53, NULL, TRUE),
(8, 5, 'Gentle Shoe Care Kit', NULL, 'Unisex', 'CR-SC-008', 'A compact kit for routine shoe cleaning and care.', 22.00, 27, NULL, TRUE);

INSERT INTO product_colors (product_id, color_name, color_code)
VALUES
(1, 'Natural White', '#F3F0E7'),
(1, 'Charcoal', '#343633'),
(2, 'Forest Green', '#485A49');

INSERT INTO product_sizes (product_id, size_label)
VALUES
(1, 'UK 6'), (1, 'UK 7'), (1, 'UK 8'), (1, 'UK 9'),
(2, 'UK 7'), (2, 'UK 8'), (2, 'UK 9'), (2, 'UK 10');

-- Saved delivery addresses belong to the five customer accounts.
INSERT INTO addresses
    (address_id, user_id, full_name, phone, address_line, city, state, pincode)
VALUES
(1, 1, 'Avery Morgan', '+1-415-555-0101', '120 Market Street, Apt 4', 'San Francisco', 'California', '94105'),
(2, 1, 'Avery Morgan', '+1-415-555-0101', '88 Pine Street', 'San Francisco', 'California', '94104'),
(3, 2, 'Jordan Lee', '+1-206-555-0102', '410 Cedar Avenue', 'Seattle', 'Washington', '98101'),
(4, 3, 'Samira Patel', '+1-312-555-0103', '27 Lakeview Drive', 'Chicago', 'Illinois', '60601'),
(5, 4, 'Elliot Chen', '+1-212-555-0104', '605 Spring Street, Unit 8', 'New York', 'New York', '10012'),
(6, 5, 'Riley Brooks', '+1-303-555-0105', '19 Pearl Street', 'Boulder', 'Colorado', '80302');

-- One active cart per customer, enforced by the unique user_id constraint.
INSERT INTO cart (cart_id, user_id) VALUES
(1, 1),
(2, 2),
(3, 3),
(4, 4),
(5, 5);

-- Cart lines refer to existing carts and catalog products.
INSERT INTO cart_items (cart_item_id, cart_id, product_id, quantity) VALUES
(1, 1, 3, 1),
(2, 1, 6, 2),
(3, 2, 1, 1),
(4, 2, 7, 1),
(5, 3, 4, 1),
(6, 4, 8, 1),
(7, 5, 2, 1),
(8, 5, 5, 1);

-- Five orders reference addresses owned by the same customer as each order.
INSERT INTO orders (order_id, user_id, address_id, total_amount, order_status, created_at) VALUES
(101, 1, 1, 121.00, 'DELIVERED', '2026-10-12 10:15:00'),
(102, 2, 3, 109.00, 'CONFIRMED', '2026-10-18 14:30:00'),
(103, 3, 4, 156.00, 'SHIPPED', '2026-10-23 09:45:00'),
(104, 4, 5, 64.00, 'PENDING', '2026-11-02 16:20:00'),
(105, 5, 6, 72.00, 'CONFIRMED', '2026-11-08 11:05:00');

-- Order lines preserve the purchased names and prices; line sums match order totals.
INSERT INTO order_items
    (order_item_id, order_id, product_id, product_name_snapshot, unit_price, quantity, line_total)
VALUES
(1, 101, 1, 'Everyday Wool Runner', 89.00, 1, 89.00),
(2, 101, 6, 'Merino Crew Socks', 16.00, 2, 32.00),
(3, 102, 2, 'Trail Knit Runner', 109.00, 1, 109.00),
(4, 103, 4, 'Merino Crew Sweater', 118.00, 1, 118.00),
(5, 103, 3, 'Organic Cotton Tee', 38.00, 1, 38.00),
(6, 104, 5, 'Recycled Crossbody Bag', 64.00, 1, 64.00),
(7, 105, 7, 'Everyday Canvas Tote', 28.00, 1, 28.00),
(8, 105, 8, 'Gentle Shoe Care Kit', 22.00, 2, 44.00);

-- Each order has one payment record; demo UPI examples are simulated, not real transactions.
INSERT INTO payments
    (payment_id, order_id, payment_method, payment_status, transaction_reference, amount, created_at)
VALUES
(1, 101, 'DEMO_UPI', 'PAID', 'DEMO-UPI-20261012-001', 121.00, '2026-10-12 10:15:05'),
(2, 102, 'COD', 'PENDING', NULL, 109.00, '2026-10-18 14:30:05'),
(3, 103, 'DEMO_UPI', 'PAID', 'DEMO-UPI-20261023-003', 156.00, '2026-10-23 09:45:05'),
(4, 104, 'COD', 'PENDING', NULL, 64.00, '2026-11-02 16:20:05'),
(5, 105, 'DEMO_UPI', 'PAID', 'DEMO-UPI-20261108-005', 72.00, '2026-11-08 11:05:05');
