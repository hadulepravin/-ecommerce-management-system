-- Read-only examples for the live Flask database schema.
-- Change the variables below before running the related reports.
USE ecommerce_db;

SET @search_term = '';
SET @audience = '';
SET @customer_id = 0;
SET @order_id = 0;
SET @low_stock_limit = 5;

-- 1. Product catalog with categories and current stock.
SELECT p.id, p.name, p.brand, p.audience, p.slug AS sku, c.name AS category,
       p.price, p.discount_price, p.stock, p.is_active
FROM products p
LEFT JOIN categories c ON c.id = p.category_id
ORDER BY p.name;

-- 2. Search products by name, brand, description, or audience; optionally filter a collection.
SELECT p.id, p.name, p.brand, p.audience, p.slug AS sku, c.name AS category,
       p.price, p.stock
FROM products p
LEFT JOIN categories c ON c.id = p.category_id
WHERE COALESCE(p.is_active, TRUE) = TRUE
  AND (p.name LIKE CONCAT('%', @search_term, '%')
       OR p.description LIKE CONCAT('%', @search_term, '%')
       OR p.brand LIKE CONCAT('%', @search_term, '%')
       OR p.audience LIKE CONCAT('%', @search_term, '%'))
  AND (@audience = '' OR p.audience = @audience)
ORDER BY p.name;

-- 3. Cart contents and database-calculated line totals for one customer.
SELECT c.user_id, ci.id AS cart_item_id, p.name AS product_name,
       ci.selected_color, ci.selected_color_code, ci.selected_size,
       ci.quantity,
       CASE
           WHEN p.discount_price IS NOT NULL
                AND p.discount_price > 0 AND p.discount_price < p.price
           THEN p.discount_price ELSE p.price
       END AS unit_price,
       CASE
           WHEN p.discount_price IS NOT NULL
                AND p.discount_price > 0 AND p.discount_price < p.price
           THEN p.discount_price ELSE p.price
       END * ci.quantity AS line_total
FROM cart c
JOIN cart_items ci ON ci.cart_id = c.id
JOIN products p ON p.id = ci.product_id
WHERE c.user_id = @customer_id
ORDER BY ci.id;

-- 4. Order and payment history for one customer.
SELECT o.id, o.order_number, o.created_at, o.status AS order_status,
       o.total_amount, o.payment_method, p.status AS payment_status
FROM orders o
LEFT JOIN payments p ON p.order_id = o.id
WHERE o.user_id = @customer_id
ORDER BY o.created_at DESC, o.id DESC;

-- 5. Snapshot line items for one order.
SELECT oi.product_name, oi.product_color_snapshot,
       oi.product_color_code_snapshot, oi.product_size_snapshot,
       oi.unit_price, oi.quantity, oi.total_price
FROM order_items oi
WHERE oi.order_id = @order_id
ORDER BY oi.id;

-- 6. Paid sales total.
SELECT COALESCE(SUM(amount), 0) AS paid_sales
FROM payments
WHERE UPPER(status) = 'PAID';

-- 7. Best-selling products, excluding cancelled orders.
SELECT oi.product_name, SUM(oi.quantity) AS units_sold,
       SUM(oi.total_price) AS sales_amount
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE UPPER(o.status) <> 'CANCELLED'
GROUP BY oi.product_id, oi.product_name
ORDER BY units_sold DESC, oi.product_name
LIMIT 10;

-- 8. Products at or below the selected low-stock threshold.
SELECT id, name, slug AS sku, stock
FROM products
WHERE COALESCE(is_active, TRUE) = TRUE
  AND stock <= @low_stock_limit
ORDER BY stock, name;

-- 9. Duplicate cart lines; this should return no rows during normal app use.
SELECT cart_id, product_id, COUNT(*) AS duplicate_count
FROM cart_items
GROUP BY cart_id, product_id
HAVING COUNT(*) > 1;

-- 10. Detect order totals that do not match their stored line snapshots.
SELECT id AS order_item_id, order_id, unit_price, quantity, total_price
FROM order_items
WHERE total_price <> unit_price * quantity;

-- 11. Detect orders whose saved address belongs to a different customer.
SELECT o.id AS order_id, o.user_id AS order_customer_id,
       a.user_id AS address_customer_id
FROM orders o
JOIN addresses a ON a.id = o.address_id
WHERE o.user_id <> a.user_id;

-- 12. Product gallery images in display order.
SELECT p.id AS product_id, p.name AS product_name,
       pi.image_url, pi.sort_order
FROM product_images pi
JOIN products p ON p.id = pi.product_id
ORDER BY p.name, pi.sort_order, pi.id;
