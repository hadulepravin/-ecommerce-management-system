-- Run once against the existing Flask runtime database.
-- The current products.image_url remains the cover image.
-- product_images already stores gallery files; add a stable display order.

ALTER TABLE product_images
    ADD COLUMN sort_order SMALLINT UNSIGNED NOT NULL DEFAULT 0 AFTER image_url,
    ADD INDEX idx_product_images_order (product_id, sort_order, id);
