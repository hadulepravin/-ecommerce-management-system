# FOOTERA

A small Flask and MySQL college project for managing an online catalog, customer carts, checkout, orders, and basic store administration. The storefront uses an original, minimal design inspired by modern premium e-commerce sites; it does not use Allbirds branding or proprietary assets.

## 1. Project introduction

Customers can browse a MySQL-backed catalog, register and sign in, manage a cart, select or add a delivery address, and place a demo UPI or cash-on-delivery order. Administrators can manage catalog records, inventory, customers, orders, payments, and basic reports.

## 2. Project objectives

- Demonstrate relational database design, keys, constraints, joins, and SQL-backed pages.
- Use Flask routes and Jinja templates to connect the database to a responsive website.
- Practice password hashing, role-based access, CSRF protection, parameterized SQL, and transaction-based checkout.
- Keep demo payments simulated; no real payment credentials or gateway are used.

## 3. Technologies

- Windows and VS Code
- Python 3.14.4
- Flask 3.1.3
- MySQL Server 8.0.46 and MySQL Workbench
- `mysql-connector-python` 26.10.0
- `python-dotenv`
- Flask-WTF for CSRF protection
- HTML, CSS, JavaScript, and Flask/Jinja templates

Install the versions declared in [requirements.txt](./requirements.txt). Use a supported Python version compatible with the packages installed in the existing virtual environment.

## 4. Project folder structure

```text
ecommerce_dbms/
├── .env.example                 # Placeholder configuration; no real credentials
├── .env                         # Local settings; ignored by Git
├── .gitignore
├── README.md
├── app.py                       # Flask routes, authentication, and order logic
├── db.py                        # MySQL connection/context helpers
├── requirements.txt
├── test_db.py                   # MySQL connection smoke test
├── database/
│   ├── schema.sql               # Academic schema and sample data
│   ├── product_options_migration.sql # One-time migration for existing runtime DB
│   ├── product_audience_migration.sql # One-time Men/Women/Unisex collection migration
│   ├── product_kids_audience_migration.sql # One-time Kids collection migration
│   ├── product_gallery_migration.sql # One-time product image gallery migration
│   └── queries.sql              # Read-only queries for the live Flask schema
├── templates/
│   ├── admin/                   # Admin dashboard and management pages
│   ├── base.html
│   ├── home.html
│   ├── products.html
│   ├── product_detail.html
│   ├── cart.html
│   ├── checkout.html
│   ├── demo_payment.html
│   ├── orders.html
│   ├── order_detail.html
│   ├── login.html
│   ├── register.html
│   └── 404.html
├── static/
│   ├── css/
│   │   ├── site.css
│   │   └── admin.css
│   ├── images/
│   │   ├── category-shoe-*.jpg # Local sample images for empty category cards
│   │   └── product-placeholder.svg
│   ├── js/
│   │   └── site.js
│   └── uploads/                 # Created for admin product image uploads; ignored
└── venv/                        # Local virtual environment; do not commit
```

## 5. Database table descriptions

The academic schema in `database/schema.sql` defines these nine core tables plus three supporting product tables:

| Table | Purpose |
|---|---|
| `users` | Customer/admin identity, email, optional phone, password hash, and role |
| `categories` | Unique product category names and descriptions |
| `products` | Shoe category, Men/Women/Kids/Unisex collection, optional brand, SKU, description, price, shared stock, image, and active state |
| `product_images` | Additional gallery images for a product; the product's `image_url` remains its cover |
| `product_colors` | Product color names and HEX color codes |
| `product_sizes` | Available shoe-size labels for each product |
| `addresses` | Delivery addresses owned by users |
| `cart` | One active cart per user |
| `cart_items` | Product/quantity lines and the chosen color and size |
| `orders` | Customer order, delivery address, amount, status, and timestamp |
| `order_items` | Product, price, color, size, and quantity snapshots for each order |
| `payments` | One payment record per order, method, state, reference, and amount |

## 6. Database relationships

- One user can own multiple addresses and orders; each user has at most one cart.
- One category can contain multiple products.
- Each product has a Men, Women, Kids, or Unisex collection label, separate from its shoe category.
- One product can have multiple colors and sizes; all options share the product's stock.
- One product can have multiple additional gallery images, shown alongside its cover on the product page.
- A cart has multiple cart items; each line saves its selected color and size. Duplicate product/color/size combinations merge into one line.
- An order belongs to one user and one delivery address and contains one or more order items.
- Order items preserve the selected color and size as snapshots; an order has one payment record.
- Product and order-item relationships preserve historical order-line snapshots.

The application also checks that a selected address belongs to the signed-in customer.

## 7. Installation

1. Install Python and MySQL Server, then create or confirm the MySQL connection in MySQL Workbench.
2. Open PowerShell in the project directory:

   ```powershell
   Set-Location 'C:\Users\DELL\OneDrive\Desktop\ecommerce_dbms'
   ```

3. Keep the existing `venv` if it is already present. Do not replace it without a reason.
4. Configure `.env` as described below.
5. Install packages and run the database connection check before starting Flask.

## 8. Activate the virtual environment

PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, allow it for the current process only, then activate:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

Command Prompt:

```bat
venv\Scripts\activate.bat
```

## 9. Install packages

With the virtual environment active:

```powershell
python -m pip install -r requirements.txt
```

## 10. `.env` configuration

Copy `.env.example` to `.env` only if a local `.env` does not already exist. Edit the values locally; never commit `.env` or paste real credentials into source code.

```dotenv
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=replace_with_your_local_mysql_password
MYSQL_DATABASE=ecommerce_db

FLASK_SECRET_KEY=generate_a_long_random_secret_locally
FLASK_HOST=127.0.0.1
FLASK_PORT=5000
SESSION_COOKIE_SECURE=false
```

Set `SESSION_COOKIE_SECURE=true` when serving the application over HTTPS. Keep it `false` for local HTTP development.

## 11. MySQL database setup

The local project is configured for the existing `ecommerce_db` database. Verify the connection settings in `.env`, then run:

```powershell
python test_db.py
```

The current Flask application uses the existing, extended database layout (for example, `users.id/name`, `products.id/name/stock`, and `orders.id/status`). The academic `database/schema.sql` uses different column names (for example, `users.user_id/full_name`, `products.product_id/product_name/stock_quantity`, and `orders.order_id/order_status`).

**Important:** these two layouts are not interchangeable. Do not run `database/schema.sql` against the existing application database. The script drops and recreates its tables and can destroy current data. A schema migration/reconciliation is required before using that script as a fresh-install schema for this Flask application.

To add the color/size feature to the existing Flask database, run `database/product_options_migration.sql` once against `ecommerce_db`. It creates the product option tables and adds selection/snapshot columns without dropping existing data. Product stock stays shared across all colors and sizes.

To add the Men/Women/Unisex collection option, run `database/product_audience_migration.sql` once against `ecommerce_db`. It adds a checked `products.audience` column and index without dropping existing data; existing products default to `Unisex`.

To add Kids to the existing collection choices, run `database/product_kids_audience_migration.sql` once after the audience migration. It updates only the `products.audience` CHECK constraint and preserves existing product data.

To add multiple product images, run `database/product_gallery_migration.sql` once against `ecommerce_db`. It adds display ordering to the existing `product_images` table without changing existing product covers or dropping gallery data.

## 12. Execute `schema.sql` in MySQL Workbench

Only use `database/schema.sql` in a disposable MySQL environment after backing up any data. It contains `DROP TABLE IF EXISTS` statements for its tables. It does not drop the database itself.

1. Create/connect to a disposable MySQL instance or backup the target database.
2. In Workbench, choose **File > Open SQL Script** and open `database/schema.sql`.
3. Read the script before execution. Confirm the selected database and that replacing the listed tables is intended.
4. Execute the script with the lightning-bolt button.
5. Refresh the Schemas panel and confirm the core tables, product option/gallery tables, and sample rows.

Do not use the script to initialize the current Flask runtime database until the schema mismatch described above has been resolved.

## 13. Execute `queries.sql` in MySQL Workbench

`database/queries.sql` contains read-only catalog, gallery, cart, order, sales, low-stock, duplicate-cart-line, and consistency queries for the current Flask runtime schema. It does not modify records.

1. Connect to the existing `ecommerce_db` schema in Workbench.
2. Open `database/queries.sql` with **File > Open SQL Script**.
3. Change `@search_term`, `@audience`, `@customer_id`, `@order_id`, and `@low_stock_limit` near the top as needed.
4. Execute the script. Review each result grid; the consistency queries should return no rows when the corresponding data is consistent.

These queries target the current runtime layout, not the differently named academic layout created by `schema.sql`.

## 14. Run the Flask application

From the activated virtual environment and project directory:

```powershell
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Stop the development server with `Ctrl+C`.

## 15. Demo customer and admin login

- **Customer:** select **Join us** or open `/register`, create an account with a valid email and a password of at least eight characters, optionally enter a mobile number, then sign in at `/login`.
- **Administrator:** open `/admin/login` and use the credentials for an existing database account whose role is `admin`. No default plaintext admin password is published or stored in this repository. The password in MySQL must be a Werkzeug hash.
- Separate demo customer and administrator accounts are provisioned in the currently configured local database. Their generated credentials are provided separately and are not stored in the source files or this README.

If no admin credentials are available, generate a hash locally in the activated environment:

```powershell
python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass()))"
```

For the current Flask database layout only, insert that generated hash into a new admin row using the `users(name, email, password_hash, role, is_active)` columns. Do not paste the chosen password or hash into this README or commit it. The `schema.sql` layout uses different `users` columns.

## 16. Customer functionality

- Register, sign in, and sign out.
- Use the header search field to search the catalog; filter by shoe category or Men, Women, Kids, and Unisex collections, and sort products.
- Browse Men, Women, and Kids collection links on the home page; category cards use available images from the newest active product in each category or rotate through local sample shoe photos when no image is available, while Unisex remains available for existing product filtering and administration.
- View product price and available stock.
- Browse the product cover and additional images on the product detail page.
- Choose an available product color and shoe size; the chosen options are saved with the cart and order.
- Add products to a cart, update quantities, and remove items.
- Guests can submit an item from its product page, then register or sign in to continue with that item and its selected options in their cart.
- Choose a saved delivery address or add a new one at checkout.
- Place a simulated Demo UPI or COD order.
- View personal order history and order details.

## 17. Admin functionality

Use `/admin/login` for the separate admin sign-in. A signed-in admin can use **Register admin** in the sidebar to create another administrator account; the new admin can then sign in at `/admin/login`. Passwords are stored as Werkzeug hashes. In Add/Edit Product, price remains the only required field; other fields are optional. On Add, blank names and SKUs are generated automatically; on Edit, blank names and SKUs keep their current values. Product audience choices are Men, Women, Kids, and Unisex (default); stock defaults to zero, and category and images can be omitted (a placeholder image is shown). The form accepts JPG/JPEG, PNG, and WEBP covers and gallery images up to 8 MB each. The forms also include a Shoes Brand dropdown with 20 brands, repeatable color-name/HEX-code and shoe-size options, and gallery-image removal controls. Product collection, brand, color, size, and image data are stored in MySQL and shown in the customer catalog/detail page. Stock is shared across a product's colors and sizes. Select the profile indicator in the top-right of the admin area to open `/admin/profile`, which displays the signed-in administrator's name, email, role, and account creation date. The role-protected admin area also includes database-backed dashboard statistics, product/category management, stock updates, customer and order views, payment records, and basic sales reports. Product uploads are stored under `static/uploads/`.

## 18. Demo payment

Demo UPI is a simulated flow, not a payment gateway. Checkout creates a pending payment record; the customer then confirms on a separate page. Confirmation marks it `PAID` and generates a server-side `DEMO-UPI-...` reference. The flow does not collect UPI IDs, card details, bank details, or real payment credentials. COD orders remain `PENDING` for payment.

## 19. ER diagram

The ER diagram is represented by the nine core tables, product image/option relationships, and the product collection attribute in sections 5 and 6; no separate diagram image is included. In Workbench, use **Database > Reverse Engineer**, select the target schema and related tables, then generate an EER diagram. Use the existing runtime schema for an application diagram; reverse-engineering the academic `schema.sql` tables produces a different model.

## 20. Limitations and future scope

- The academic schema and the current Flask runtime schema have different names and columns. Reconcile or migrate them before using `schema.sql` for a fresh application install.
- Demo UPI does not move money or verify an actual UPI transaction.
- No email delivery, password reset, shipping carrier, tax calculation, or production payment gateway is included.
- In the current runtime layout, the admin SKU field is stored in the unique `products.slug` column.
- Future work could add a reviewed migration, automated regression tests, order cancellation/restocking rules, and a real gateway sandbox.

## Verification notes

The Flask application was exercised against the configured MySQL database using temporary records that were removed afterward. Checks covered customer registration/login/logout and hashed-password verification; invalid-email rejection; admin login; category and product add/edit/delete; product image upload and cleanup; gallery ordering, customer thumbnails, gallery edits/removal, over-limit rejection, and orphan-file cleanup; catalog search; cart changes; stock checks; database-derived prices; Demo UPI confirmation; COD; order ownership; transaction rollback; order-status updates; and sales/top-product reports.

All 18 statements in `database/queries.sql` were executed against the configured database through the project MySQL connector; the three consistency queries returned no rows. The gallery ordering migration was applied to the existing `product_images` table without dropping data. MySQL Workbench GUI execution was not confirmed in this session. Python compilation and Pylance syntax validation passed, and temporary audience/gallery test products and uploaded images were removed. The live database was not reset; the schema mismatch described above remains unresolved.
