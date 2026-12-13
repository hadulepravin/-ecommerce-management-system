-- Run once against the existing Flask runtime database to support product colors and sizes.
-- Product stock remains shared across all colors and sizes.

CREATE TABLE product_colors (
    id INT NOT NULL AUTO_INCREMENT,
    product_id INT NOT NULL,
    color_name VARCHAR(50) NOT NULL,
    color_code CHAR(7) NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_product_colors_name UNIQUE (product_id, color_name),
    CONSTRAINT fk_product_colors_product FOREIGN KEY (product_id)
        REFERENCES products (id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE product_sizes (
    id INT NOT NULL AUTO_INCREMENT,
    product_id INT NOT NULL,
    size_label VARCHAR(20) NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_product_sizes_label UNIQUE (product_id, size_label),
    CONSTRAINT fk_product_sizes_product FOREIGN KEY (product_id)
        REFERENCES products (id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE=InnoDB;

ALTER TABLE cart_items
    ADD COLUMN selected_color VARCHAR(50) NOT NULL DEFAULT '',
    ADD COLUMN selected_color_code CHAR(7) NOT NULL DEFAULT '',
    ADD COLUMN selected_size VARCHAR(20) NOT NULL DEFAULT '',
    ADD UNIQUE KEY uq_cart_product_options
        (cart_id, product_id, selected_color, selected_size);

ALTER TABLE order_items
    ADD COLUMN product_color_snapshot VARCHAR(50) NULL,
    ADD COLUMN product_color_code_snapshot CHAR(7) NULL,
    ADD COLUMN product_size_snapshot VARCHAR(20) NULL;
