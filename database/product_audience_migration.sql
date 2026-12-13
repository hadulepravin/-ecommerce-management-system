-- Run once against the existing Flask runtime database.
-- Existing products are assigned to Unisex so they remain visible.

ALTER TABLE products
    ADD COLUMN audience VARCHAR(20) NOT NULL DEFAULT 'Unisex' AFTER brand,
    ADD CONSTRAINT chk_products_audience
        CHECK (audience IN ('Men', 'Women', 'Unisex')),
    ADD INDEX idx_products_audience_active (audience, is_active);
