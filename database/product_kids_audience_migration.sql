-- Run once after product_audience_migration.sql against the existing Flask database.
-- This only expands the allowed collection values; existing product rows are preserved.

ALTER TABLE products
    DROP CHECK chk_products_audience,
    ADD CONSTRAINT chk_products_audience
        CHECK (audience IN ('Men', 'Women', 'Kids', 'Unisex'));
