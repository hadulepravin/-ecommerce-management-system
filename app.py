"""Flask backend routes for the FOOTERA storefront."""

import os
import re
import secrets
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from uuid import uuid4

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect, generate_csrf
from mysql.connector import IntegrityError
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash

from db import (
    DatabaseConfigurationError,
    DatabaseConnectionError,
    database_cursor,
)

load_dotenv(Path(__file__).resolve().with_name(".env"))

app = Flask(__name__)
secret_key = os.getenv("FLASK_SECRET_KEY")
if not secret_key:
    raise RuntimeError("FLASK_SECRET_KEY must be configured in the project .env file.")

MAX_PRODUCT_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PRODUCT_IMAGES = 6
app.config.update(
    SECRET_KEY=secret_key,
    MAX_CONTENT_LENGTH=MAX_PRODUCT_IMAGE_BYTES * MAX_PRODUCT_IMAGES + 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower()
    in {"1", "true", "yes"},
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    SESSION_REFRESH_EACH_REQUEST=False,
)
csrf = CSRFProtect(app)
LOW_STOCK_THRESHOLD = 5
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
UPLOAD_DIRECTORY = Path(app.static_folder) / "uploads"
SHOE_BRANDS = (
    "Nike",
    "Adidas",
    "Puma",
    "Reebok",
    "Skechers",
    "New Balance",
    "Asics",
    "Converse",
    "Vans",
    "Fila",
    "Bata",
    "Campus",
    "Woodland",
    "Red Tape",
    "Under Armour",
    "Jordan",
    "Crocs",
    "Liberty",
    "Hush Puppies",
    "Decathlon",
)
PRODUCT_AUDIENCES = ("Men", "Women", "Kids", "Unisex")
CATEGORY_PLACEHOLDER_IMAGES = (
    "images/category-shoe-1.jpg",
    "images/category-shoe-2.jpg",
    "images/category-shoe-3.jpg",
    "images/category-shoe-4.jpg",
)

PRODUCT_COLUMNS = """
    p.id AS product_id, p.category_id, p.name AS product_name, p.slug, p.brand,
    p.audience,
    p.description, p.short_description, p.price,
    CASE
        WHEN p.discount_price IS NOT NULL
             AND p.discount_price > 0 AND p.discount_price < p.price
        THEN p.discount_price ELSE p.price
    END AS display_price,
    p.stock AS stock_quantity, p.image_url, p.featured, p.rating,
    c.name AS category_name
"""


class CheckoutError(Exception):
    """An expected checkout validation failure with an HTTP status."""

    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


@app.errorhandler(CSRFError)
def handle_csrf_error(error):
    app.logger.warning("Rejected request with an invalid CSRF token.")
    return jsonify({"error": "A valid CSRF token is required."}), 400


@app.errorhandler(DatabaseConfigurationError)
def handle_database_configuration_error(error):
    app.logger.error("Database configuration error: %s", error)
    return jsonify({"error": "The database is not configured correctly."}), 500


@app.errorhandler(DatabaseConnectionError)
def handle_database_connection_error(error):
    app.logger.error("Database connection error: %s", error)
    return jsonify({"error": "The database is currently unavailable."}), 503


@app.errorhandler(mysql.connector.Error)
def handle_database_error(error):
    app.logger.exception("A MySQL operation failed.")
    return jsonify({"error": "A database operation failed."}), 503


def _role_required(role):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                flash("Sign in to continue.", "error")
                endpoint = "admin_login" if role == "admin" else "customer_login"
                return redirect(url_for(endpoint))
            if session.get("role") != role:
                flash("You are not authorized to view that page.", "error")
                return redirect(url_for("home"))
            return view(*args, **kwargs)

        return wrapped

    return decorate


customer_required = _role_required("customer")
admin_required = _role_required("admin")


@app.template_filter("money")
def money(value):
    return f"₹{Decimal(value):,.2f}"


@app.template_filter("image_src")
def image_src(value):
    if value and value.startswith(("https://", "http://")):
        return value
    if value and value.startswith(("uploads/", "images/")):
        return url_for("static", filename=value)
    return url_for("static", filename="images/product-placeholder.svg")


@app.context_processor
def inject_template_helpers():
    return {"csrf_token": generate_csrf, "current_year": date.today().year}


def _slugify(value):
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")


def _save_product_image(upload):
    filename = secure_filename(upload.filename or "")
    extension = Path(filename).suffix.lower()
    if not filename or extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Choose a JPG, PNG, or WEBP product image.")

    upload.stream.seek(0, os.SEEK_END)
    image_size = upload.stream.tell()
    upload.stream.seek(0)
    if image_size > MAX_PRODUCT_IMAGE_BYTES:
        raise ValueError("Each product image must be 8 MB or less.")

    header = upload.stream.read(12)
    upload.stream.seek(0)
    valid_image = (
        (extension == ".png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
        or (extension in {".jpg", ".jpeg"} and header.startswith(b"\xff\xd8\xff"))
        or (
            extension == ".webp"
            and header[:4] == b"RIFF"
            and header[8:12] == b"WEBP"
        )
    )
    if not valid_image:
        raise ValueError("The uploaded file is not a valid image of that type.")

    UPLOAD_DIRECTORY.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{extension}"
    target = UPLOAD_DIRECTORY / stored_name
    try:
        upload.save(target)
    except OSError:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            app.logger.exception("Could not remove a partially saved product image.")
        raise
    return f"uploads/{stored_name}"


def _remove_product_image(image_path):
    if not image_path or not image_path.startswith("uploads/"):
        return True
    target = (UPLOAD_DIRECTORY / Path(image_path).name).resolve()
    if target.parent != UPLOAD_DIRECTORY.resolve():
        return False
    try:
        target.unlink(missing_ok=True)
    except OSError:
        app.logger.exception("Could not remove uploaded product image %s.", target.name)
        return False
    return True


def _remove_product_images(image_paths):
    removed = True
    for image_path in image_paths:
        if image_path and not _remove_product_image(image_path):
            removed = False
    return removed


def _save_gallery_images(uploads):
    gallery_uploads = [upload for upload in uploads if upload and upload.filename]
    if len(gallery_uploads) > MAX_PRODUCT_IMAGES - 1:
        raise ValueError(
            f"Choose no more than {MAX_PRODUCT_IMAGES - 1} additional product images."
        )

    saved_images = []
    try:
        for upload in gallery_uploads:
            saved_images.append(_save_product_image(upload))
    except (OSError, ValueError):
        _remove_product_images(saved_images)
        raise
    return saved_images


def _gallery_removal_ids(product_images):
    raw_ids = request.form.getlist("remove_gallery_image")
    try:
        removal_ids = {int(image_id) for image_id in raw_ids}
    except ValueError as error:
        raise ValueError("Choose valid gallery images to remove.") from error

    available_ids = {image["id"] for image in product_images}
    if not removal_ids.issubset(available_ids):
        raise ValueError("One or more selected gallery images are unavailable.")
    return removal_ids


def _product_form_data(
    *,
    existing_brand=None,
    existing_name=None,
    existing_sku=None,
    existing_description="",
    existing_short_description=None,
    existing_audience=None,
    existing_is_active=None,
):
    name = (
        request.form.get("name", "").strip()
        or existing_name
        or f"Untitled product {uuid4().hex[:8]}"
    )
    sku = request.form.get("sku", "").strip() or existing_sku or f"auto-{uuid4().hex}"
    brand = request.form.get("brand", "").strip()
    audience = (
        request.form.get("audience", existing_audience or "Unisex").strip()
        or existing_audience
        or "Unisex"
    )
    colors, sizes = _product_option_form_data()
    short_description = existing_short_description or ""
    description = existing_description
    raw_category_id = request.form.get("category_id", "").strip()
    raw_price = request.form.get("price", "").strip()
    raw_stock = request.form.get("stock", "").strip()
    raw_is_active = request.form.get("is_active")

    if not raw_price:
        raise ValueError("Product price is required.")
    try:
        category_id = int(raw_category_id) if raw_category_id else None
        price = Decimal(raw_price)
        stock = int(raw_stock) if raw_stock else 0
    except (ValueError, InvalidOperation):
        raise ValueError("Check the price, stock quantity, and selected category.")

    if len(name) > 180 or len(sku) > 180:
        raise ValueError("Product name or SKU is too long.")
    if len(brand) > 80:
        raise ValueError("Choose a valid shoe brand.")
    if brand and brand not in SHOE_BRANDS and brand != existing_brand:
        raise ValueError("Choose a shoe brand from the list.")
    if audience not in PRODUCT_AUDIENCES:
        raise ValueError("Choose Men, Women, Kids, or Unisex for the product collection.")
    if len(short_description) > 255 or len(description) > 60000:
        raise ValueError("Product description exceeds the allowed length.")
    try:
        price = price.quantize(Decimal("0.01"))
    except InvalidOperation as error:
        raise ValueError("Enter a valid product price.") from error
    if not price.is_finite() or price <= 0 or price >= Decimal("100000000"):
        raise ValueError("Enter a price greater than zero with at most 8 digits.")
    if stock < 0 or stock > 2147483647:
        raise ValueError("Stock quantity must be a non-negative whole number.")
    if raw_is_active not in {None, "", "0", "1"}:
        raise ValueError("Choose a valid product status.")

    return {
        "name": name,
        "sku": sku,
        "brand": brand or None,
        "audience": audience,
        "colors": colors,
        "sizes": sizes,
        "category_id": category_id,
        "price": price,
        "stock": stock,
        "short_description": short_description,
        "description": description,
        "is_active": (
            raw_is_active == "1"
            if raw_is_active in {"0", "1"}
            else existing_is_active if existing_is_active is not None else True
        ),
    }


def _active_categories(cursor):
    cursor.execute(
        "SELECT id, name FROM categories WHERE COALESCE(is_active, TRUE) = TRUE ORDER BY name"
    )
    return cursor.fetchall()


def _product_options(cursor, product_id):
    cursor.execute(
        """
        SELECT color_name, color_code
        FROM product_colors
        WHERE product_id = %s
        ORDER BY id
        """,
        (product_id,),
    )
    colors = cursor.fetchall()
    cursor.execute(
        """
        SELECT size_label
        FROM product_sizes
        WHERE product_id = %s
        ORDER BY id
        """,
        (product_id,),
    )
    sizes = cursor.fetchall()
    return colors, sizes


def _product_option_form_data():
    color_names = request.form.getlist("color_name")
    color_codes = request.form.getlist("color_code")
    if len(color_names) != len(color_codes) or len(color_names) > 20:
        raise ValueError("Enter no more than 20 complete color options.")

    colors = []
    seen_colors = set()
    for raw_name, raw_code in zip(color_names, color_codes):
        color_name = raw_name.strip()
        color_code = raw_code.strip()
        if not color_name and not color_code:
            continue
        if not color_name or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color_code):
            raise ValueError("Each color needs a name and a valid HEX color code.")
        if len(color_name) > 50:
            raise ValueError("Color names must be 50 characters or fewer.")
        if color_name.casefold() in seen_colors:
            raise ValueError("Color names must be unique for a product.")
        seen_colors.add(color_name.casefold())
        colors.append(
            {"color_name": color_name, "color_code": color_code.upper()}
        )

    size_labels = request.form.getlist("size_label")
    if len(size_labels) > 30:
        raise ValueError("Enter no more than 30 shoe sizes.")
    sizes = []
    seen_sizes = set()
    for raw_size in size_labels:
        size_label = raw_size.strip()
        if not size_label:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ./-]{0,19}", size_label):
            raise ValueError("Use a valid shoe size up to 20 characters.")
        if size_label.casefold() in seen_sizes:
            raise ValueError("Shoe sizes must be unique for a product.")
        seen_sizes.add(size_label.casefold())
        sizes.append({"size_label": size_label})

    return colors, sizes


def _replace_product_options(cursor, product_id, colors, sizes):
    cursor.execute("DELETE FROM product_colors WHERE product_id = %s", (product_id,))
    cursor.execute("DELETE FROM product_sizes WHERE product_id = %s", (product_id,))
    if colors:
        cursor.executemany(
            """
            INSERT INTO product_colors (product_id, color_name, color_code)
            VALUES (%s, %s, %s)
            """,
            [
                (product_id, color["color_name"], color["color_code"])
                for color in colors
            ],
        )
    if sizes:
        cursor.executemany(
            "INSERT INTO product_sizes (product_id, size_label) VALUES (%s, %s)",
            [(product_id, size["size_label"]) for size in sizes],
        )


def _authenticate(email, password, role):
    if not email or not password:
        return None
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT id AS user_id, name AS full_name, email, password_hash, role
            FROM users
            WHERE email = %s AND role = %s AND is_active = TRUE
            """,
            (email.strip().lower(), role),
        )
        user = cursor.fetchone()

    if user is None or not check_password_hash(user["password_hash"], password):
        return None
    return user


def _fetch_products(
    cursor, *, sort="newest", limit=8, category_id=None, audience=None, search=None
):
    filters = ["COALESCE(p.is_active, TRUE) = TRUE"]
    parameters = []
    if category_id is not None:
        filters.append("p.category_id = %s")
        parameters.append(category_id)
    if audience is not None:
        filters.append("p.audience = %s")
        parameters.append(audience)
    if search:
        pattern = f"%{search}%"
        filters.append(
            "(p.name LIKE %s OR p.description LIKE %s OR p.brand LIKE %s "
            "OR p.audience LIKE %s)"
        )
        parameters.extend((pattern, pattern, pattern, pattern))
    where_clause = " WHERE " + " AND ".join(filters)

    ordering = {
        "newest": "p.created_at DESC, p.id DESC",
        "price-low": "display_price ASC, p.id DESC",
        "price-high": "display_price DESC, p.id DESC",
        "featured": "p.featured DESC, p.created_at DESC, p.id DESC",
    }
    if sort == "bestselling":
        query = f"""
            SELECT {PRODUCT_COLUMNS},
                   (SELECT COALESCE(SUM(oi.quantity), 0)
                    FROM order_items oi
                    JOIN orders o ON o.id = oi.order_id
                    WHERE oi.product_id = p.id AND UPPER(o.status) <> 'CANCELLED')
                   AS units_sold
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            {where_clause}
            ORDER BY units_sold DESC, p.featured DESC, p.created_at DESC
            LIMIT %s
        """
        parameters.append(limit)
        cursor.execute(query, tuple(parameters))
        return cursor.fetchall()

    query = f"""
        SELECT {PRODUCT_COLUMNS}
        FROM products p
        LEFT JOIN categories c ON c.id = p.category_id
        {where_clause}
        ORDER BY {ordering.get(sort, ordering["newest"])} LIMIT %s
    """
    parameters.append(limit)
    cursor.execute(query, tuple(parameters))
    return cursor.fetchall()


def _cart_items(cursor, user_id):
    cursor.execute(
        """
        SELECT ci.id AS cart_item_id, p.id AS product_id,
               p.name AS product_name, p.image_url, p.stock,
               ci.selected_color, ci.selected_color_code, ci.selected_size,
               CASE
                   WHEN p.discount_price IS NOT NULL
                        AND p.discount_price > 0 AND p.discount_price < p.price
                   THEN p.discount_price ELSE p.price
               END AS unit_price,
               ci.quantity,
               (CASE
                   WHEN p.discount_price IS NOT NULL
                        AND p.discount_price > 0 AND p.discount_price < p.price
                   THEN p.discount_price ELSE p.price
               END * ci.quantity) AS line_total
        FROM cart c
        LEFT JOIN cart_items ci ON ci.cart_id = c.id
        LEFT JOIN products p ON p.id = ci.product_id
        WHERE c.user_id = %s
        ORDER BY ci.id
        """,
        (user_id,),
    )
    return [row for row in cursor.fetchall() if row["product_id"] is not None]


def _cart_total(items):
    return sum((item["line_total"] for item in items), Decimal("0.00"))


def _redirect_after_authentication(role):
    pending_cart_item = session.get("pending_cart_item")
    if role == "customer" and isinstance(pending_cart_item, dict):
        product_id = pending_cart_item.get("product_id")
        if isinstance(product_id, int) and product_id > 0:
            return redirect(url_for("add_to_cart", product_id=product_id))
        session.pop("pending_cart_item", None)
    endpoint = "admin_dashboard" if role == "admin" else "home"
    return redirect(url_for(endpoint))


def _render_cart():
    with database_cursor() as (_, cursor):
        items = _cart_items(cursor, session["user_id"])
    return render_template("cart.html", items=items, total=_cart_total(items))


def _login_response(user):
    pending_cart_item = session.get("pending_cart_item")
    session.clear()
    session.permanent = True
    session["user_id"] = user["user_id"]
    session["role"] = user["role"]
    session["full_name"] = user["full_name"]
    if user["role"] == "customer" and pending_cart_item is not None:
        session["pending_cart_item"] = pending_cart_item
    flash(f"Welcome back, {user['full_name'].split()[0]}.", "success")
    return _redirect_after_authentication(user["role"])


@app.get("/")
def home():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT id, name, slug, image_url
            FROM categories
            WHERE COALESCE(is_active, TRUE) = TRUE
            ORDER BY name
            """
        )
        categories = cursor.fetchall()
        cursor.execute(
            """
            SELECT category_id, product_id, image_url
            FROM (
                SELECT p.category_id, p.id AS product_id, p.image_url,
                       p.created_at AS product_created_at,
                       0 AS sort_order, 0 AS image_id
                FROM products p
                WHERE COALESCE(p.is_active, TRUE) = TRUE
                  AND p.category_id IS NOT NULL
                  AND p.image_url IS NOT NULL
                  AND p.image_url <> ''
                UNION ALL
                SELECT p.category_id, p.id AS product_id, pi.image_url,
                       p.created_at AS product_created_at,
                       pi.sort_order, pi.id AS image_id
                FROM products p
                JOIN product_images pi ON pi.product_id = p.id
                WHERE COALESCE(p.is_active, TRUE) = TRUE
                  AND p.category_id IS NOT NULL
                  AND pi.image_url <> ''
            ) AS category_product_images
            ORDER BY category_id, product_created_at DESC, product_id DESC,
                     sort_order, image_id
            """
        )
        category_image_rows = cursor.fetchall()
        product_ids_by_category = {}
        product_images_by_category = {}
        for image in category_image_rows:
            category_id = image["category_id"]
            if category_id not in product_ids_by_category:
                product_ids_by_category[category_id] = image["product_id"]
                product_images_by_category[category_id] = []
            if (
                image["product_id"] == product_ids_by_category[category_id]
                and len(product_images_by_category[category_id]) < 4
                and image["image_url"] not in product_images_by_category[category_id]
            ):
                product_images_by_category[category_id].append(image["image_url"])
        placeholder_index = 0
        for category in categories:
            category["preview_images"] = (
                [category["image_url"]]
                if category["image_url"]
                else product_images_by_category.get(category["id"], [])
            )
            if not category["preview_images"]:
                category["preview_images"] = [
                    CATEGORY_PLACEHOLDER_IMAGES[placeholder_index]
                ]
                placeholder_index = (placeholder_index + 1) % len(
                    CATEGORY_PLACEHOLDER_IMAGES
                )
        featured_products = _fetch_products(cursor, sort="featured", limit=4)
        new_arrivals = _fetch_products(cursor, sort="newest", limit=4)
        bestsellers = _fetch_products(cursor, sort="bestselling", limit=4)
    return render_template(
        "home.html",
        categories=categories,
        audiences=("Men", "Women", "Kids"),
        featured_products=featured_products,
        new_arrivals=new_arrivals,
        bestsellers=bestsellers,
        hero_image=(
            "https://images.pexels.com/photos/31879998/pexels-photo-31879998.jpeg"
            "?auto=compress&cs=tinysrgb&w=1600"
        ),
        editorial_image=(
            "https://images.pexels.com/photos/17430802/pexels-photo-17430802.jpeg"
            "?auto=compress&cs=tinysrgb&w=1200"
        ),
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    full_name = request.form.get("full_name", "")
    email = request.form.get("email", "")
    password = request.form.get("password", "")
    raw_phone = request.form.get("phone", "").strip()
    full_name = full_name.strip()
    email = email.strip().lower()
    if not full_name or not email or not password:
        flash("Please complete each field.", "error")
        return redirect(url_for("register"))
    if len(full_name) > 120 or len(email) > 120 or len(password) > 256 or len(raw_phone) > 30:
        flash("One or more fields exceed the allowed length.", "error")
        return redirect(url_for("register"))
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        flash("Enter a valid email address.", "error")
        return redirect(url_for("register"))
    phone = re.sub(r"[\s()-]", "", raw_phone)
    if phone and not re.fullmatch(r"\+?\d{7,15}", phone):
        flash("Enter a valid mobile number with 7 to 15 digits.", "error")
        return redirect(url_for("register"))
    if len(password) < 8:
        flash("Choose a password with at least 8 characters.", "error")
        return redirect(url_for("register"))

    password_hash = generate_password_hash(password)
    try:
        with database_cursor() as (connection, cursor):
            connection.start_transaction()
            cursor.execute(
                """
                INSERT INTO users (name, email, password_hash, role, is_active, phone)
                VALUES (%s, %s, %s, %s, TRUE, %s)
                """,
                (full_name, email, password_hash, "customer", phone or None),
            )
            user_id = cursor.lastrowid
            cursor.execute("INSERT INTO cart (user_id) VALUES (%s)", (user_id,))
            connection.commit()
    except IntegrityError as error:
        if error.errno == 1062:
            flash("An account with that email already exists.", "error")
            return redirect(url_for("register"))
        raise

    pending_cart_item = session.get("pending_cart_item")
    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    session["role"] = "customer"
    session["full_name"] = full_name
    if pending_cart_item is not None:
        session["pending_cart_item"] = pending_cart_item
    flash("Your account is ready. Welcome to FOOTERA.", "success")
    return _redirect_after_authentication("customer")


@app.route("/login", methods=["GET", "POST"])
def customer_login():
    if request.method == "GET":
        return render_template("login.html", is_admin=False)
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    if not email or not password:
        flash("Enter your email and password.", "error")
        return redirect(url_for("customer_login"))
    user = _authenticate(email, password, "customer")
    if user is None:
        flash("We couldn't match that email and password.", "error")
        return redirect(url_for("customer_login"))
    return _login_response(user)


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "GET":
        return render_template("login.html", is_admin=True)
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    if not email or not password:
        flash("Enter your email and password.", "error")
        return redirect(url_for("admin_login"))
    user = _authenticate(email, password, "admin")
    if user is None:
        flash("We couldn't match that admin email and password.", "error")
        return redirect(url_for("admin_login"))
    return _login_response(user)


@app.route("/admin/register", methods=["GET", "POST"])
@admin_required
def admin_register():
    if request.method == "GET":
        return render_template("admin/register.html")

    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not full_name or not email or not password or not confirm_password:
        flash("Please complete each field.", "error")
        return redirect(url_for("admin_register"))
    if len(full_name) > 120 or len(email) > 120 or len(password) > 256:
        flash("One or more fields exceed the allowed length.", "error")
        return redirect(url_for("admin_register"))
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        flash("Enter a valid email address.", "error")
        return redirect(url_for("admin_register"))
    if len(password) < 8:
        flash("Choose a password with at least 8 characters.", "error")
        return redirect(url_for("admin_register"))
    if password != confirm_password:
        flash("The passwords do not match.", "error")
        return redirect(url_for("admin_register"))

    try:
        with database_cursor() as (connection, cursor):
            cursor.execute(
                """
                INSERT INTO users (name, email, password_hash, role, is_active)
                VALUES (%s, %s, %s, %s, TRUE)
                """,
                (full_name, email, generate_password_hash(password), "admin"),
            )
            connection.commit()
    except IntegrityError as error:
        if error.errno == 1062:
            flash("An account with that email already exists.", "error")
            return redirect(url_for("admin_register"))
        raise

    flash("Admin account registered. They can now sign in at /admin/login.", "success")
    return redirect(url_for("admin_register"))


@app.post("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("home"))


@app.get("/products")
def products():
    raw_category_id = request.args.get("category_id", "").strip()
    category_id = None
    if raw_category_id:
        try:
            category_id = int(raw_category_id)
        except ValueError:
            flash("Choose a valid product category.", "error")
            return redirect(url_for("products"))

    search = request.args.get("q", "").strip()[:100]
    raw_audience = request.args.get("audience", "").strip()
    if raw_audience and raw_audience not in PRODUCT_AUDIENCES:
        flash("Choose a valid product collection.", "error")
        return redirect(url_for("products"))
    audience = raw_audience or None
    sort = request.args.get("sort", "newest")
    if sort not in {"newest", "price-low", "price-high"}:
        sort = "newest"

    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT id, name, slug
            FROM categories
            WHERE COALESCE(is_active, TRUE) = TRUE
            ORDER BY name
            """
        )
        categories = cursor.fetchall()
        products_found = _fetch_products(
            cursor,
            sort=sort,
            limit=100,
            category_id=category_id,
            audience=audience,
            search=search,
        )
    return render_template(
        "products.html",
        categories=categories,
        products=products_found,
        selected_category=category_id,
        selected_audience=audience,
        audiences=PRODUCT_AUDIENCES,
        search=search,
        sort=sort,
    )


@app.get("/product/<int:product_id>")
def product_detail(product_id):
    colors = []
    sizes = []
    gallery_images = []
    with database_cursor() as (_, cursor):
        cursor.execute(
            f"""
            SELECT {PRODUCT_COLUMNS}
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            WHERE p.id = %s AND COALESCE(p.is_active, TRUE) = TRUE
            """,
            (product_id,),
        )
        product = cursor.fetchone()
        if product is not None:
            colors, sizes = _product_options(cursor, product_id)
            cursor.execute(
                """
                SELECT id, image_url, sort_order
                FROM product_images
                WHERE product_id = %s
                ORDER BY sort_order, id
                """,
                (product_id,),
            )
            gallery_images = cursor.fetchall()
    if product is None:
        return render_template("404.html"), 404
    product_gallery = []
    if product["image_url"]:
        product_gallery.append({"image_url": product["image_url"]})
    product_gallery.extend(gallery_images)
    return render_template(
        "product_detail.html",
        product=product,
        colors=colors,
        sizes=sizes,
        product_gallery=product_gallery,
    )


@app.get("/cart")
@customer_required
def view_cart():
    return _render_cart()


@app.route("/cart/add/<int:product_id>", methods=["GET", "POST"])
def add_to_cart(product_id):
    if request.method == "GET":
        if session.get("role") != "customer" or not session.get("user_id"):
            flash("Sign in to continue.", "error")
            return redirect(url_for("customer_login"))
        pending_cart_item = session.pop("pending_cart_item", None)
        if (
            not isinstance(pending_cart_item, dict)
            or pending_cart_item.get("product_id") != product_id
        ):
            return redirect(url_for("view_cart"))
        quantity_value = pending_cart_item.get("quantity", "1")
        selected_color = pending_cart_item.get("color", "").strip()
        selected_size = pending_cart_item.get("size", "").strip()
    else:
        if session.get("role") != "customer" or not session.get("user_id"):
            if session.get("user_id"):
                flash("You are not authorized to add items to a customer cart.", "error")
                return redirect(url_for("home"))
            session["pending_cart_item"] = {
                "product_id": product_id,
                "quantity": request.form.get("quantity", "1"),
                "color": request.form.get("color", "").strip(),
                "size": request.form.get("size", "").strip(),
            }
            flash("Sign in or create an account to add this item to your cart.", "error")
            return redirect(url_for("customer_login"))
        quantity_value = request.form.get("quantity", "1")
        selected_color = request.form.get("color", "").strip()
        selected_size = request.form.get("size", "").strip()

    try:
        quantity = int(quantity_value)
    except ValueError:
        flash("Choose a valid quantity.", "error")
        return redirect(url_for("product_detail", product_id=product_id))
    if quantity < 1:
        flash("Quantity must be at least one.", "error")
        return redirect(url_for("product_detail", product_id=product_id))

    with database_cursor() as (connection, cursor):
        connection.start_transaction()
        cursor.execute(
            """
            SELECT stock, COALESCE(is_active, TRUE) AS is_active
            FROM products
            WHERE id = %s
            FOR UPDATE
            """,
            (product_id,),
        )
        product = cursor.fetchone()
        if product is None or not product["is_active"]:
            connection.rollback()
            flash("That product is no longer available.", "error")
            return redirect(url_for("products"))

        cursor.execute(
            "SELECT color_name, color_code FROM product_colors WHERE product_id = %s",
            (product_id,),
        )
        colors = cursor.fetchall()
        selected_color_code = ""
        if colors:
            selected_color_option = next(
                (color for color in colors if color["color_name"] == selected_color),
                None,
            )
            if selected_color_option is None:
                connection.rollback()
                flash("Choose an available product color.", "error")
                return redirect(url_for("product_detail", product_id=product_id))
            selected_color_code = selected_color_option["color_code"]
        elif selected_color:
            connection.rollback()
            flash("That product does not have color options.", "error")
            return redirect(url_for("product_detail", product_id=product_id))

        cursor.execute(
            "SELECT size_label FROM product_sizes WHERE product_id = %s",
            (product_id,),
        )
        sizes = cursor.fetchall()
        if sizes and selected_size not in {size["size_label"] for size in sizes}:
            connection.rollback()
            flash("Choose an available product size.", "error")
            return redirect(url_for("product_detail", product_id=product_id))
        if not sizes and selected_size:
            connection.rollback()
            flash("That product does not have size options.", "error")
            return redirect(url_for("product_detail", product_id=product_id))

        cursor.execute(
            "SELECT id AS cart_id FROM cart WHERE user_id = %s FOR UPDATE",
            (session["user_id"],),
        )
        cart = cursor.fetchone()
        if cart is None:
            cursor.execute("INSERT INTO cart (user_id) VALUES (%s)", (session["user_id"],))
            cart_id = cursor.lastrowid
        else:
            cart_id = cart["cart_id"]

        cursor.execute(
            """
            SELECT id, quantity
            FROM cart_items
            WHERE cart_id = %s AND product_id = %s
              AND selected_color = %s AND selected_size = %s
            FOR UPDATE
            """,
            (cart_id, product_id, selected_color, selected_size),
        )
        existing_item = cursor.fetchone()
        cursor.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS quantity
            FROM cart_items
            WHERE cart_id = %s AND product_id = %s
            """,
            (cart_id, product_id),
        )
        cart_product_quantity = cursor.fetchone()["quantity"]
        if cart_product_quantity + quantity > product["stock"]:
            connection.rollback()
            flash("There isn't enough stock for that quantity.", "error")
            return redirect(url_for("product_detail", product_id=product_id))

        if existing_item:
            new_quantity = existing_item["quantity"] + quantity
            cursor.execute(
                "UPDATE cart_items SET quantity = %s WHERE id = %s",
                (new_quantity, existing_item["id"]),
            )
        else:
            cursor.execute(
                """
                INSERT INTO cart_items
                    (cart_id, product_id, quantity, selected_color,
                     selected_color_code, selected_size)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    cart_id,
                    product_id,
                    quantity,
                    selected_color,
                    selected_color_code,
                    selected_size,
                ),
            )
        connection.commit()

    flash("Added to your cart.", "success")
    return redirect(url_for("view_cart"))


@app.post("/cart/update/<int:cart_item_id>")
@customer_required
def update_cart_item(cart_item_id):
    try:
        quantity = int(request.form.get("quantity", ""))
    except ValueError:
        flash("Choose a valid quantity.", "error")
        return redirect(url_for("view_cart"))
    if quantity < 1:
        flash("Quantity must be at least one.", "error")
        return redirect(url_for("view_cart"))

    with database_cursor() as (connection, cursor):
        connection.start_transaction()
        cursor.execute(
            """
            SELECT ci.id, ci.cart_id, ci.product_id, p.stock
            FROM cart_items ci
            JOIN cart c ON c.id = ci.cart_id
            JOIN products p ON p.id = ci.product_id
            WHERE ci.id = %s AND c.user_id = %s
            FOR UPDATE
            """,
            (cart_item_id, session["user_id"]),
        )
        item = cursor.fetchone()
        if item is None:
            connection.rollback()
            flash("That cart item is no longer available.", "error")
            return redirect(url_for("view_cart"))
        cursor.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS quantity
            FROM cart_items
            WHERE cart_id = %s AND product_id = %s AND id <> %s
            """,
            (item["cart_id"], item["product_id"], item["id"]),
        )
        other_quantity = cursor.fetchone()["quantity"]
        if other_quantity + quantity > item["stock"]:
            connection.rollback()
            flash("There isn't enough stock for that quantity.", "error")
            return redirect(url_for("view_cart"))
        cursor.execute(
            "UPDATE cart_items SET quantity = %s WHERE id = %s",
            (quantity, cart_item_id),
        )
        connection.commit()

    flash("Cart updated.", "success")
    return redirect(url_for("view_cart"))


@app.post("/cart/remove/<int:cart_item_id>")
@customer_required
def remove_cart_item(cart_item_id):
    with database_cursor() as (connection, cursor):
        cursor.execute(
            """
            DELETE ci
            FROM cart_items ci
            JOIN cart c ON c.id = ci.cart_id
            WHERE ci.id = %s AND c.user_id = %s
            """,
            (cart_item_id, session["user_id"]),
        )
        removed = cursor.rowcount
        connection.commit()
    flash("Item removed from your cart." if removed else "Cart item not found.",
          "success" if removed else "error")
    return redirect(url_for("view_cart"))


@app.route("/checkout", methods=["GET", "POST"])
@customer_required
def checkout():
    if request.method == "GET":
        with database_cursor() as (_, cursor):
            cursor.execute(
                """
                SELECT id, label, full_name, line1, city, state, postal_code,
                       country, is_default
                FROM addresses
                WHERE user_id = %s
                ORDER BY is_default DESC, id DESC
                """,
                (session["user_id"],),
            )
            addresses = cursor.fetchall()
            items = _cart_items(cursor, session["user_id"])
        if not items:
            flash("Your cart is empty.", "error")
            return redirect(url_for("view_cart"))
        return render_template(
            "checkout.html",
            addresses=addresses,
            items=items,
            total=_cart_total(items),
        )

    payment_method = request.form.get("payment_method", "").upper()
    if payment_method not in {"DEMO_UPI", "COD"}:
        flash("Choose a payment method.", "error")
        return redirect(url_for("checkout"))

    raw_address_id = request.form.get("address_id", "").strip()
    new_address = None
    if not raw_address_id:
        new_address = {
            "full_name": request.form.get("full_name", "").strip(),
            "phone": request.form.get("phone", "").strip(),
            "line1": request.form.get("line1", "").strip(),
            "line2": request.form.get("line2", "").strip(),
            "city": request.form.get("city", "").strip(),
            "state": request.form.get("state", "").strip(),
            "postal_code": request.form.get("postal_code", "").strip(),
            "country": request.form.get("country", "").strip(),
        }
        if not all(
            new_address[key]
            for key in ("full_name", "phone", "line1", "city", "state", "postal_code", "country")
        ):
            flash("Complete the delivery address fields.", "error")
            return redirect(url_for("checkout"))
        if (
            len(new_address["full_name"]) > 120
            or len(new_address["phone"]) > 30
            or len(new_address["line1"]) > 255
            or len(new_address["line2"]) > 255
            or len(new_address["city"]) > 100
            or len(new_address["state"]) > 100
            or len(new_address["postal_code"]) > 20
            or len(new_address["country"]) > 100
        ):
            flash("One or more delivery address fields are too long.", "error")
            return redirect(url_for("checkout"))
        address_id = None
    else:
        try:
            address_id = int(raw_address_id)
        except ValueError:
            flash("Choose a valid delivery address.", "error")
            return redirect(url_for("checkout"))

    try:
        with database_cursor() as (connection, cursor):
            connection.start_transaction()
            try:
                if new_address is not None:
                    cursor.execute(
                        """
                        INSERT INTO addresses
                            (user_id, label, full_name, phone, line1, line2,
                             city, state, postal_code, country, is_default)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, FALSE)
                        """,
                        (
                            session["user_id"],
                            "Delivery",
                            new_address["full_name"],
                            new_address["phone"],
                            new_address["line1"],
                            new_address["line2"] or None,
                            new_address["city"],
                            new_address["state"],
                            new_address["postal_code"],
                            new_address["country"],
                        ),
                    )
                    address_id = cursor.lastrowid
                else:
                    cursor.execute(
                        """
                        SELECT id AS address_id
                        FROM addresses
                        WHERE id = %s AND user_id = %s
                        FOR UPDATE
                        """,
                        (address_id, session["user_id"]),
                    )
                    if cursor.fetchone() is None:
                        raise CheckoutError("Delivery address not found.", 404)

                cursor.execute(
                    "SELECT id AS cart_id FROM cart WHERE user_id = %s FOR UPDATE",
                    (session["user_id"],),
                )
                cart = cursor.fetchone()
                if cart is None:
                    raise CheckoutError("Cart not found.", 404)

                cursor.execute(
                    """
                    SELECT ci.product_id, ci.quantity, ci.selected_color,
                           ci.selected_color_code, ci.selected_size,
                           p.name AS product_name,
                           CASE
                               WHEN p.discount_price IS NOT NULL
                                    AND p.discount_price > 0 AND p.discount_price < p.price
                               THEN p.discount_price ELSE p.price
                           END AS unit_price,
                           p.stock AS stock_quantity, COALESCE(p.is_active, TRUE) AS is_active
                    FROM cart_items ci
                    JOIN products p ON p.id = ci.product_id
                    WHERE ci.cart_id = %s
                    FOR UPDATE
                    """,
                    (cart["cart_id"],),
                )
                items = cursor.fetchall()
                if not items:
                    raise CheckoutError("Your cart is empty.", 400)
                if any(not item["is_active"] for item in items):
                    raise CheckoutError("A product in your cart is unavailable.", 409)

                product_options = {}
                product_quantities = {}
                for item in items:
                    product_id = item["product_id"]
                    product_quantities[product_id] = (
                        product_quantities.get(product_id, 0) + item["quantity"]
                    )
                    if product_id not in product_options:
                        color_options, size_options = _product_options(cursor, product_id)
                        product_options[product_id] = (
                            {color["color_name"]: color["color_code"] for color in color_options},
                            {size["size_label"] for size in size_options},
                        )

                    available_colors, available_sizes = product_options[product_id]
                    if available_colors:
                        color_code = available_colors.get(item["selected_color"])
                        if color_code is None:
                            raise CheckoutError(
                                "A selected color is no longer available. Remove the item and add it again.",
                                409,
                            )
                        item["selected_color_code"] = color_code
                    elif item["selected_color"]:
                        raise CheckoutError(
                            "A selected color is no longer available. Remove the item and add it again.",
                            409,
                        )
                    if available_sizes and item["selected_size"] not in available_sizes:
                        raise CheckoutError(
                            "A selected size is no longer available. Remove the item and add it again.",
                            409,
                        )
                    if not available_sizes and item["selected_size"]:
                        raise CheckoutError(
                            "A selected size is no longer available. Remove the item and add it again.",
                            409,
                        )

                stock_by_product = {
                    item["product_id"]: item["stock_quantity"] for item in items
                }
                if any(
                    stock_by_product[product_id] < quantity
                    for product_id, quantity in product_quantities.items()
                ):
                    raise CheckoutError("One or more products have insufficient stock.", 409)

                total = _cart_total(
                    [
                        {
                            "line_total": item["unit_price"] * item["quantity"]
                        }
                        for item in items
                    ]
                )
                order_status = "PROCESSING"
                order_number = "EC-" + secrets.token_hex(8).upper()
                cursor.execute(
                    """
                    INSERT INTO orders
                        (user_id, order_number, status, subtotal, shipping_charge,
                         discount_amount, total_amount, payment_method, address_id,
                         created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                    """,
                    (
                        session["user_id"],
                        order_number,
                        order_status,
                        total,
                        Decimal("0.00"),
                        Decimal("0.00"),
                        total,
                        payment_method,
                        address_id,
                    ),
                )
                order_id = cursor.lastrowid

                for item in items:
                    line_total = item["unit_price"] * item["quantity"]
                    cursor.execute(
                        """
                        INSERT INTO order_items
                            (order_id, product_id, product_name, unit_price,
                             quantity, total_price, product_color_snapshot,
                             product_color_code_snapshot, product_size_snapshot)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            order_id,
                            item["product_id"],
                            item["product_name"],
                            item["unit_price"],
                            item["quantity"],
                            line_total,
                            item["selected_color"] or None,
                            item["selected_color_code"] or None,
                            item["selected_size"] or None,
                        ),
                    )

                cursor.execute(
                    """
                    INSERT INTO payments
                        (order_id, method, status, reference, amount, created_at)
                    VALUES (%s, %s, %s, NULL, %s, NOW())
                    """,
                    (order_id, payment_method, "PENDING", total),
                )

                for product_id, quantity in product_quantities.items():
                    cursor.execute(
                        """
                        UPDATE products
                        SET stock = stock - %s
                        WHERE id = %s AND stock >= %s
                        """,
                        (quantity, product_id, quantity),
                    )
                    if cursor.rowcount != 1:
                        raise CheckoutError(
                            "Product stock changed during checkout.", 409
                        )

                cursor.execute(
                    "DELETE FROM cart_items WHERE cart_id = %s",
                    (cart["cart_id"],),
                )
                connection.commit()
            except CheckoutError:
                connection.rollback()
                raise
            except mysql.connector.Error:
                connection.rollback()
                raise
            except Exception:
                connection.rollback()
                raise
    except CheckoutError as error:
        flash(str(error), "error")
        return redirect(url_for("checkout"))

    if payment_method == "DEMO_UPI":
        flash(
            f"Order {order_number} placed. Confirm the demo payment to complete it.",
            "success",
        )
        return redirect(url_for("demo_payment", order_id=order_id))
    flash(f"Order {order_number} confirmed. Thank you.", "success")
    return redirect(url_for("order_detail", order_id=order_id))


@app.get("/my-orders")
@customer_required
def my_orders():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT o.id AS order_id, o.order_number, o.total_amount,
                   o.status AS order_status, o.created_at,
                   p.method AS payment_method, p.status AS payment_status
            FROM orders o
            LEFT JOIN payments p ON p.order_id = o.id
            WHERE o.user_id = %s
            ORDER BY o.created_at DESC, o.id DESC
            """,
            (session["user_id"],),
        )
        orders = cursor.fetchall()
    return render_template("orders.html", orders=orders)


@app.get("/my-orders/<int:order_id>")
@customer_required
def order_detail(order_id):
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT o.id AS order_id, o.order_number, o.status AS order_status,
                   o.created_at, o.subtotal, o.shipping_charge,
                   o.discount_amount, o.total_amount, o.payment_method,
                   p.status AS payment_status, p.reference AS payment_reference,
                   a.full_name AS delivery_name, a.phone AS delivery_phone,
                   a.line1, a.line2, a.city, a.state, a.postal_code, a.country
            FROM orders o
            LEFT JOIN payments p ON p.order_id = o.id
            LEFT JOIN addresses a ON a.id = o.address_id AND a.user_id = o.user_id
            WHERE o.id = %s AND o.user_id = %s
            """,
            (order_id, session["user_id"]),
        )
        order = cursor.fetchone()
        if order is None:
            return render_template("404.html"), 404
        cursor.execute(
            """
            SELECT product_name, unit_price, quantity, total_price,
                   product_color_snapshot, product_color_code_snapshot,
                   product_size_snapshot
            FROM order_items
            WHERE order_id = %s
            ORDER BY id
            """,
            (order_id,),
        )
        items = cursor.fetchall()
    return render_template("order_detail.html", order=order, items=items)


@app.get("/payment/demo/<int:order_id>")
@customer_required
def demo_payment(order_id):
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT o.id AS order_id, o.order_number, o.total_amount,
                   o.status AS order_status, p.method, p.status
            FROM orders o
            JOIN payments p ON p.order_id = o.id
            WHERE o.id = %s AND o.user_id = %s
            """,
            (order_id, session["user_id"]),
        )
        payment = cursor.fetchone()
    if payment is None:
        return render_template("404.html"), 404
    if payment["order_status"] == "CANCELLED":
        flash("This order was cancelled and its demo payment cannot be confirmed.", "error")
        return redirect(url_for("order_detail", order_id=order_id))
    if payment["method"] != "DEMO_UPI":
        flash("This order does not use Demo UPI.", "error")
        return redirect(url_for("order_detail", order_id=order_id))
    if payment["status"] == "PAID":
        flash("The demo payment is already confirmed.", "success")
        return redirect(url_for("order_detail", order_id=order_id))
    if payment["status"] != "PENDING":
        flash("This demo payment cannot be confirmed.", "error")
        return redirect(url_for("order_detail", order_id=order_id))
    return render_template("demo_payment.html", payment=payment)


@app.post("/payment/demo/<int:order_id>/confirm")
@customer_required
def confirm_demo_payment(order_id):
    with database_cursor() as (connection, cursor):
        connection.start_transaction()
        cursor.execute(
            """
            SELECT p.id AS payment_id, o.status AS order_status,
                   p.method, p.status
            FROM orders o
            JOIN payments p ON p.order_id = o.id
            WHERE o.id = %s AND o.user_id = %s
            FOR UPDATE
            """,
            (order_id, session["user_id"]),
        )
        payment = cursor.fetchone()
        if payment is None:
            connection.rollback()
            return render_template("404.html"), 404
        if payment["order_status"] == "CANCELLED":
            connection.rollback()
            flash("This order was cancelled and its demo payment cannot be confirmed.", "error")
            return redirect(url_for("order_detail", order_id=order_id))
        if payment["method"] != "DEMO_UPI":
            connection.rollback()
            flash("This order does not use Demo UPI.", "error")
            return redirect(url_for("order_detail", order_id=order_id))
        if payment["status"] == "PAID":
            connection.commit()
            flash("The demo payment is already confirmed.", "success")
            return redirect(url_for("order_detail", order_id=order_id))
        if payment["status"] != "PENDING":
            connection.rollback()
            flash("This demo payment cannot be confirmed.", "error")
            return redirect(url_for("order_detail", order_id=order_id))

        reference = "DEMO-UPI-" + secrets.token_hex(8).upper()
        cursor.execute(
            """
            UPDATE payments
            SET status = %s, reference = %s
            WHERE id = %s AND status = %s
            """,
            ("PAID", reference, payment["payment_id"], "PENDING"),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            flash("The demo payment could not be confirmed. Please try again.", "error")
            return redirect(url_for("order_detail", order_id=order_id))
        connection.commit()
    flash("Demo payment confirmed. No real payment was made.", "success")
    return redirect(url_for("order_detail", order_id=order_id))


@app.get("/admin/dashboard")
@admin_required
def admin_dashboard():
    with database_cursor() as (_, cursor):
        cursor.execute("SELECT COUNT(*) AS total FROM products")
        products_count = cursor.fetchone()["total"]
        cursor.execute("SELECT COUNT(*) AS total FROM users WHERE role = %s", ("customer",))
        customers = cursor.fetchone()["total"]
        cursor.execute("SELECT COUNT(*) AS total FROM orders")
        orders_count = cursor.fetchone()["total"]
        cursor.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM payments WHERE UPPER(status) = %s",
            ("PAID",),
        )
        total_sales = cursor.fetchone()["total"]
        cursor.execute(
            """
            SELECT o.id, o.order_number, u.name AS customer_name, o.status,
                   o.created_at, o.total_amount, p.status AS payment_status
            FROM orders o
            JOIN users u ON u.id = o.user_id
            LEFT JOIN payments p ON p.order_id = o.id
            ORDER BY o.created_at DESC, o.id DESC
            LIMIT %s
            """,
            (8,),
        )
        recent_orders = cursor.fetchall()
        cursor.execute(
            """
            SELECT id, name, slug AS sku, stock
            FROM products
            WHERE stock <= %s AND COALESCE(is_active, TRUE) = TRUE
            ORDER BY stock, name
            LIMIT %s
            """,
            (LOW_STOCK_THRESHOLD, 8),
        )
        low_stock_products = cursor.fetchall()
    return render_template(
        "admin/dashboard.html",
        stats={
            "products": products_count,
            "customers": customers,
            "orders": orders_count,
            "sales": total_sales,
        },
        recent_orders=recent_orders,
        low_stock_products=low_stock_products,
    )


@app.get("/admin/profile")
@admin_required
def admin_profile():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT id, name, email, role, created_at
            FROM users
            WHERE id = %s AND role = %s AND is_active = TRUE
            """,
            (session["user_id"], "admin"),
        )
        profile = cursor.fetchone()
    if profile is None:
        session.clear()
        flash("Your admin account could not be found. Please sign in again.", "error")
        return redirect(url_for("admin_login"))
    return render_template("admin/profile.html", profile=profile)


@app.get("/admin/products")
@admin_required
def admin_products():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT p.id, p.name, p.slug AS sku, p.price, p.stock,
                   p.brand, p.audience, p.image_url, p.is_active,
                   c.name AS category_name
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            ORDER BY p.created_at DESC, p.id DESC
            """
        )
        products = cursor.fetchall()
    return render_template("admin/products.html", products=products)


@app.route("/admin/products/add", methods=["GET", "POST"])
@admin_required
def add_product():
    with database_cursor() as (_, cursor):
        categories = _active_categories(cursor)
    if request.method == "GET":
        return render_template(
            "admin/product_form.html",
            product=None,
            categories=categories,
            audiences=PRODUCT_AUDIENCES,
            brands=SHOE_BRANDS,
            product_images=[],
            product_colors=[],
            product_sizes=[],
            page_title="Add product",
        )

    saved_image = None
    saved_gallery_images = []
    try:
        product = _product_form_data()
        if product["category_id"] is not None:
            with database_cursor() as (_, cursor):
                cursor.execute(
                    "SELECT id FROM categories WHERE id = %s AND COALESCE(is_active, TRUE) = TRUE",
                    (product["category_id"],),
                )
                if cursor.fetchone() is None:
                    raise ValueError("Choose an active product category.")
        image = request.files.get("image")
        if image is not None and image.filename:
            saved_image = _save_product_image(image)
        saved_gallery_images = _save_gallery_images(
            request.files.getlist("gallery_images")
        )

        with database_cursor() as (connection, cursor):
            connection.start_transaction()
            try:
                cursor.execute(
                    """
                    INSERT INTO products
                        (name, slug, description, short_description, brand, audience, price,
                         stock, category_id, image_url, featured, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, FALSE, %s)
                    """,
                    (
                        product["name"],
                        product["sku"],
                        product["description"],
                        product["short_description"] or None,
                        product["brand"],
                        product["audience"],
                        product["price"],
                        product["stock"],
                        product["category_id"],
                        saved_image,
                        product["is_active"],
                    ),
                )
                product_id = cursor.lastrowid
                for sort_order, image_url in enumerate(saved_gallery_images, start=1):
                    cursor.execute(
                        """
                        INSERT INTO product_images
                            (product_id, image_url, is_primary, sort_order)
                        VALUES (%s, %s, FALSE, %s)
                        """,
                        (product_id, image_url, sort_order),
                    )
                _replace_product_options(
                    cursor, product_id, product["colors"], product["sizes"]
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
    except ValueError as error:
        _remove_product_images([saved_image, *saved_gallery_images])
        flash(str(error), "error")
        return redirect(url_for("add_product"))
    except IntegrityError as error:
        _remove_product_images([saved_image, *saved_gallery_images])
        if error.errno == 1062:
            flash("That SKU is already in use.", "error")
            return redirect(url_for("add_product"))
        raise
    except mysql.connector.Error:
        _remove_product_images([saved_image, *saved_gallery_images])
        raise
    except OSError:
        _remove_product_images([saved_image, *saved_gallery_images])
        app.logger.exception("Could not save an uploaded product image.")
        flash("The product image could not be saved.", "error")
        return redirect(url_for("add_product"))

    flash("Product added.", "success")
    return redirect(url_for("admin_products"))


@app.route("/admin/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_product(product_id):
    with database_cursor() as (_, cursor):
        categories = _active_categories(cursor)
        cursor.execute(
            """
            SELECT id, name, slug AS sku, description, short_description, price,
                   brand, audience, stock, category_id, image_url, is_active
            FROM products
            WHERE id = %s
            """,
            (product_id,),
        )
        product_record = cursor.fetchone()
        if product_record is None:
            product_images = []
            product_colors = []
            product_sizes = []
        else:
            product_colors, product_sizes = _product_options(cursor, product_id)
            cursor.execute(
                """
                SELECT id, image_url, sort_order
                FROM product_images
                WHERE product_id = %s
                ORDER BY sort_order, id
                """,
                (product_id,),
            )
            product_images = cursor.fetchall()
    if product_record is None:
        flash("Product not found.", "error")
        return redirect(url_for("admin_products"))
    if request.method == "GET":
        return render_template(
            "admin/product_form.html",
            product=product_record,
            categories=categories,
            audiences=PRODUCT_AUDIENCES,
            brands=SHOE_BRANDS,
            product_images=product_images,
            product_colors=product_colors,
            product_sizes=product_sizes,
            page_title="Edit product",
        )

    saved_image = None
    saved_gallery_images = []
    removed_gallery_urls = []
    try:
        product = _product_form_data(
            existing_brand=product_record["brand"],
            existing_name=product_record["name"],
            existing_sku=product_record["sku"],
            existing_description=product_record["description"],
            existing_short_description=product_record["short_description"],
            existing_audience=product_record["audience"],
            existing_is_active=product_record["is_active"],
        )
        removal_ids = _gallery_removal_ids(product_images)
        gallery_uploads = [
            upload
            for upload in request.files.getlist("gallery_images")
            if upload and upload.filename
        ]
        remaining_gallery_count = len(product_images) - len(removal_ids)
        if remaining_gallery_count + len(gallery_uploads) > MAX_PRODUCT_IMAGES - 1:
            raise ValueError(
                f"A product can have up to {MAX_PRODUCT_IMAGES - 1} additional images."
            )
        removed_gallery_urls = [
            image["image_url"]
            for image in product_images
            if image["id"] in removal_ids
        ]
        if product["category_id"] is not None:
            with database_cursor() as (_, cursor):
                cursor.execute(
                    "SELECT id FROM categories WHERE id = %s AND COALESCE(is_active, TRUE) = TRUE",
                    (product["category_id"],),
                )
                if cursor.fetchone() is None:
                    raise ValueError("Choose an active product category.")
        image = request.files.get("image")
        if image is not None and image.filename:
            saved_image = _save_product_image(image)
        saved_gallery_images = _save_gallery_images(gallery_uploads)
        image_path = saved_image or product_record["image_url"]

        with database_cursor() as (connection, cursor):
            connection.start_transaction()
            try:
                cursor.execute(
                    """
                    UPDATE products
                    SET name = %s, slug = %s, description = %s,
                        short_description = %s, brand = %s, audience = %s,
                        price = %s, stock = %s,
                        category_id = %s, image_url = %s, is_active = %s
                    WHERE id = %s
                    """,
                    (
                        product["name"],
                        product["sku"],
                        product["description"],
                        product["short_description"] or None,
                        product["brand"],
                        product["audience"],
                        product["price"],
                        product["stock"],
                        product["category_id"],
                        image_path,
                        product["is_active"],
                        product_id,
                    ),
                )
                for image_id in removal_ids:
                    cursor.execute(
                        """
                        DELETE FROM product_images
                        WHERE id = %s AND product_id = %s
                        """,
                        (image_id, product_id),
                    )
                    if cursor.rowcount != 1:
                        raise ValueError("One or more selected gallery images are unavailable.")
                cursor.execute(
                    """
                    SELECT COALESCE(MAX(sort_order), 0) AS max_sort_order
                    FROM product_images
                    WHERE product_id = %s
                    """,
                    (product_id,),
                )
                next_sort_order = cursor.fetchone()["max_sort_order"] + 1
                for sort_order, image_url in enumerate(
                    saved_gallery_images, start=next_sort_order
                ):
                    cursor.execute(
                        """
                        INSERT INTO product_images
                            (product_id, image_url, is_primary, sort_order)
                        VALUES (%s, %s, FALSE, %s)
                        """,
                        (product_id, image_url, sort_order),
                    )
                _replace_product_options(
                    cursor, product_id, product["colors"], product["sizes"]
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
    except ValueError as error:
        _remove_product_images([saved_image, *saved_gallery_images])
        flash(str(error), "error")
        return redirect(url_for("edit_product", product_id=product_id))
    except IntegrityError as error:
        _remove_product_images([saved_image, *saved_gallery_images])
        if error.errno == 1062:
            flash("That SKU is already in use.", "error")
            return redirect(url_for("edit_product", product_id=product_id))
        raise
    except mysql.connector.Error:
        _remove_product_images([saved_image, *saved_gallery_images])
        raise
    except OSError:
        _remove_product_images([saved_image, *saved_gallery_images])
        app.logger.exception("Could not save an uploaded product image.")
        flash("The product image could not be saved.", "error")
        return redirect(url_for("edit_product", product_id=product_id))

    old_image = (
        product_record["image_url"]
        if saved_image and product_record["image_url"] != saved_image
        else None
    )
    if not _remove_product_images([old_image, *removed_gallery_urls]):
        flash("Product updated, but one or more old images could not be removed.", "error")
    else:
        flash("Product updated.", "success")
    return redirect(url_for("admin_products"))


@app.post("/admin/products/<int:product_id>/delete")
@admin_required
def delete_product(product_id):
    with database_cursor() as (connection, cursor):
        cursor.execute("SELECT image_url FROM products WHERE id = %s", (product_id,))
        product = cursor.fetchone()
        if product is None:
            flash("Product not found.", "error")
            return redirect(url_for("admin_products"))
        cursor.execute(
            "SELECT image_url FROM product_images WHERE product_id = %s",
            (product_id,),
        )
        gallery_images = cursor.fetchall()
        cursor.execute("DELETE FROM products WHERE id = %s", (product_id,))
        connection.commit()
    image_paths = [product["image_url"]]
    image_paths.extend(image["image_url"] for image in gallery_images)
    if not _remove_product_images(image_paths):
        flash("Product deleted, but one or more uploaded images could not be removed.", "error")
    else:
        flash("Product deleted.", "success")
    return redirect(url_for("admin_products"))


@app.get("/admin/categories")
@admin_required
def admin_categories():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT c.id, c.name, c.slug, c.description, c.is_active,
                   COUNT(p.id) AS product_count
            FROM categories c
            LEFT JOIN products p ON p.category_id = c.id
            GROUP BY c.id
            ORDER BY c.name
            """
        )
        categories = cursor.fetchall()
    return render_template("admin/categories.html", categories=categories)


@app.route("/admin/categories/add", methods=["GET", "POST"])
@admin_required
def add_category():
    if request.method == "GET":
        return render_template("admin/category_form.html", category=None, page_title="Add category")
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    slug = _slugify(name)
    if not name or len(name) > 100 or not slug or len(description) > 5000:
        flash("Enter a category name and a valid description.", "error")
        return redirect(url_for("add_category"))
    try:
        with database_cursor() as (connection, cursor):
            cursor.execute(
                "INSERT INTO categories (name, slug, description, is_active) VALUES (%s, %s, %s, TRUE)",
                (name, slug, description or None),
            )
            connection.commit()
    except IntegrityError as error:
        if error.errno == 1062:
            flash("A category with that name already exists.", "error")
            return redirect(url_for("add_category"))
        raise
    flash("Category added.", "success")
    return redirect(url_for("admin_categories"))


@app.route("/admin/categories/<int:category_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_category(category_id):
    with database_cursor() as (_, cursor):
        cursor.execute(
            "SELECT id, name, slug, description, is_active FROM categories WHERE id = %s",
            (category_id,),
        )
        category = cursor.fetchone()
    if category is None:
        flash("Category not found.", "error")
        return redirect(url_for("admin_categories"))
    if request.method == "GET":
        return render_template(
            "admin/category_form.html",
            category=category,
            page_title="Edit category",
        )

    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    slug = _slugify(name)
    if not name or len(name) > 100 or not slug or len(description) > 5000:
        flash("Enter a category name and a valid description.", "error")
        return redirect(url_for("edit_category", category_id=category_id))
    try:
        with database_cursor() as (connection, cursor):
            cursor.execute(
                """
                UPDATE categories
                SET name = %s, slug = %s, description = %s,
                    is_active = %s
                WHERE id = %s
                """,
                (
                    name,
                    slug,
                    description or None,
                    request.form.get("is_active") == "1",
                    category_id,
                ),
            )
            connection.commit()
    except IntegrityError as error:
        if error.errno == 1062:
            flash("A category with that name already exists.", "error")
            return redirect(url_for("edit_category", category_id=category_id))
        raise
    flash("Category updated.", "success")
    return redirect(url_for("admin_categories"))


@app.post("/admin/categories/<int:category_id>/delete")
@admin_required
def delete_category(category_id):
    with database_cursor() as (connection, cursor):
        cursor.execute("SELECT id FROM categories WHERE id = %s FOR UPDATE", (category_id,))
        if cursor.fetchone() is None:
            flash("Category not found.", "error")
            return redirect(url_for("admin_categories"))
        cursor.execute("SELECT COUNT(*) AS total FROM products WHERE category_id = %s", (category_id,))
        if cursor.fetchone()["total"]:
            flash("Reassign or remove this category’s products before deleting it.", "error")
            return redirect(url_for("admin_categories"))
        cursor.execute("DELETE FROM categories WHERE id = %s", (category_id,))
        connection.commit()
    flash("Category deleted.", "success")
    return redirect(url_for("admin_categories"))


@app.get("/admin/inventory")
@admin_required
def admin_inventory():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT p.id, p.name, p.slug AS sku, p.stock, p.is_active,
                   c.name AS category_name
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            ORDER BY p.stock, p.name
            """
        )
        products = cursor.fetchall()
    return render_template(
        "admin/inventory.html",
        products=products,
        low_stock_threshold=LOW_STOCK_THRESHOLD,
    )


@app.post("/admin/inventory/<int:product_id>")
@admin_required
def update_inventory(product_id):
    try:
        stock = int(request.form.get("stock", ""))
    except ValueError:
        flash("Enter a valid whole-number stock quantity.", "error")
        return redirect(url_for("admin_inventory"))
    if stock < 0 or stock > 2147483647:
        flash("Stock must be a non-negative whole number.", "error")
        return redirect(url_for("admin_inventory"))
    with database_cursor() as (connection, cursor):
        cursor.execute("UPDATE products SET stock = %s WHERE id = %s", (stock, product_id))
        updated = cursor.rowcount > 0
        if not updated:
            cursor.execute("SELECT id FROM products WHERE id = %s FOR UPDATE", (product_id,))
            updated = cursor.fetchone() is not None
        connection.commit()
    flash("Stock updated." if updated else "Product not found.",
          "success" if updated else "error")
    return redirect(url_for("admin_inventory"))


ORDER_STATUSES = ("PROCESSING", "SHIPPED", "DELIVERED", "CANCELLED")


@app.get("/admin/orders")
@admin_required
def admin_orders():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT o.id, o.order_number, u.name AS customer_name, o.created_at,
                   o.total_amount, o.status AS order_status,
                   COALESCE(p.status, 'UNPAID') AS payment_status
            FROM orders o
            JOIN users u ON u.id = o.user_id
            LEFT JOIN payments p ON p.order_id = o.id
            ORDER BY o.created_at DESC, o.id DESC
            """
        )
        orders = cursor.fetchall()
    return render_template("admin/orders.html", orders=orders, statuses=ORDER_STATUSES)


@app.post("/admin/orders/<int:order_id>/status")
@admin_required
def update_order_status(order_id):
    status = request.form.get("status", "").upper()
    if status not in ORDER_STATUSES:
        flash("Choose a valid order status.", "error")
        return redirect(url_for("admin_orders"))
    with database_cursor() as (connection, cursor):
        cursor.execute("UPDATE orders SET status = %s WHERE id = %s", (status, order_id))
        updated = cursor.rowcount > 0
        if not updated:
            cursor.execute("SELECT id FROM orders WHERE id = %s FOR UPDATE", (order_id,))
            updated = cursor.fetchone() is not None
        connection.commit()
    flash("Order status updated." if updated else "Order not found.",
          "success" if updated else "error")
    return redirect(url_for("admin_orders"))


@app.get("/admin/customers")
@admin_required
def admin_customers():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT u.id, u.name, u.email, u.phone, u.created_at,
                   COUNT(o.id) AS order_count,
                   COALESCE(SUM(o.total_amount), 0) AS lifetime_value
            FROM users u
            LEFT JOIN orders o ON o.user_id = u.id
            WHERE u.role = %s
            GROUP BY u.id
            ORDER BY u.created_at DESC, u.id DESC
            """,
            ("customer",),
        )
        customers = cursor.fetchall()
    return render_template("admin/customers.html", customers=customers)


@app.get("/admin/customers/<int:customer_id>")
@admin_required
def admin_customer_detail(customer_id):
    with database_cursor() as (_, cursor):
        cursor.execute(
            "SELECT id, name, email, phone, created_at FROM users WHERE id = %s AND role = %s",
            (customer_id, "customer"),
        )
        customer = cursor.fetchone()
        if customer is None:
            flash("Customer not found.", "error")
            return redirect(url_for("admin_customers"))
        cursor.execute(
            """
            SELECT o.id, o.order_number, o.created_at, o.status,
                   o.total_amount, p.status AS payment_status
            FROM orders o
            LEFT JOIN payments p ON p.order_id = o.id
            WHERE o.user_id = %s
            ORDER BY o.created_at DESC, o.id DESC
            """,
            (customer_id,),
        )
        orders = cursor.fetchall()
    return render_template(
        "admin/customer_detail.html",
        customer=customer,
        orders=orders,
    )


@app.get("/admin/payments")
@admin_required
def admin_payments():
    with database_cursor() as (_, cursor):
        cursor.execute(
            """
            SELECT p.id, p.order_id, o.order_number, u.name AS customer_name,
                   p.method, p.status, p.amount, p.reference, p.created_at
            FROM payments p
            JOIN orders o ON o.id = p.order_id
            JOIN users u ON u.id = o.user_id
            ORDER BY p.created_at DESC, p.id DESC
            """
        )
        payments = cursor.fetchall()
    return render_template("admin/payments.html", payments=payments)


@app.get("/admin/reports")
@admin_required
def admin_reports():
    with database_cursor() as (_, cursor):
        cursor.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_sales FROM payments WHERE UPPER(status) = %s",
            ("PAID",),
        )
        total_sales = cursor.fetchone()["total_sales"]
        cursor.execute(
            """
            SELECT oi.product_name, SUM(oi.quantity) AS units_sold,
                   SUM(oi.total_price) AS sales_amount
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE UPPER(o.status) <> 'CANCELLED'
            GROUP BY oi.product_id, oi.product_name
            ORDER BY units_sold DESC, oi.product_name
            LIMIT %s
            """,
            (10,),
        )
        top_products = cursor.fetchall()
        cursor.execute(
            """
            SELECT u.id, u.name, u.email, COUNT(o.id) AS order_count,
                   COALESCE(SUM(o.total_amount), 0) AS order_total
            FROM users u
            LEFT JOIN orders o ON o.user_id = u.id
            WHERE u.role = %s
            GROUP BY u.id
            ORDER BY order_count DESC, u.name
            """,
            ("customer",),
        )
        customer_orders = cursor.fetchall()
    return render_template(
        "admin/reports.html",
        total_sales=total_sales,
        top_products=top_products,
        customer_orders=customer_orders,
    )

if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_PORT", "5000")),
    )
