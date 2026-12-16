
import os
from decimal import Decimal, InvalidOperation

import psycopg
from dotenv import load_dotenv
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from psycopg.rows import dict_row
from psycopg.errors import UniqueViolation, ForeignKeyViolation
from flask import Flask, render_template, jsonify, request, session

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=8 * 60 * 60
)


def login_required(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "Please log in to continue", "code": "AUTH_REQUIRED"}), 401
        return function(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return jsonify({"error": "Please log in to continue", "code": "AUTH_REQUIRED"}), 401
            if session.get("role") not in roles:
                return jsonify({"error": "You do not have permission to perform this action"}), 403
            return function(*args, **kwargs)
        return wrapped
    return decorator


# -----------------------------------------
# DATABASE CONFIGURATION
# -----------------------------------------

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "host.docker.internal"),
    "port": os.getenv("DB_PORT", "5433"),
    "dbname": os.getenv("DB_NAME", "freshmart"),
    "user": os.getenv("DB_USER", "freshmart_user"),
    "password": os.getenv("DB_PASSWORD", "freshmart123")
}


def get_db_connection():
    return psycopg.connect(
        **DB_CONFIG,
        row_factory=dict_row
    )


# -----------------------------------------
# CREATE DATABASE TABLES
# -----------------------------------------

def create_tables():
    with get_db_connection() as conn:
        with conn.cursor() as cur:

            cur.execute("""
                CREATE TABLE IF NOT EXISTS suppliers (
                    id SERIAL PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    email VARCHAR(150) UNIQUE NOT NULL,
                    phone VARCHAR(30),
                    address TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id SERIAL PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    sku VARCHAR(50) UNIQUE NOT NULL,
                    price NUMERIC(10,2) NOT NULL,
                    stock_quantity INTEGER NOT NULL DEFAULT 0,
                    supplier_id INTEGER REFERENCES suppliers(id),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS customers (
                    id SERIAL PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    email VARCHAR(150) UNIQUE NOT NULL,
                    phone VARCHAR(30),
                    loyalty_points INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS sales (
                    id SERIAL PRIMARY KEY,
                    customer_id INTEGER REFERENCES customers(id),
                    total_amount NUMERIC(10,2) NOT NULL,
                    sale_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS sale_items (
                    id SERIAL PRIMARY KEY,
                    sale_id INTEGER REFERENCES sales(id),
                    product_id INTEGER REFERENCES products(id),
                    quantity INTEGER NOT NULL,
                    unit_price NUMERIC(10,2) NOT NULL,
                    subtotal NUMERIC(10,2) NOT NULL
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS stock_receipts (
                    id SERIAL PRIMARY KEY,
                    product_id INTEGER REFERENCES products(id),
                    supplier_id INTEGER REFERENCES suppliers(id),
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    notes TEXT,
                    received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)


            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    username VARCHAR(80) UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role VARCHAR(20) NOT NULL CHECK (role IN ('admin', 'cashier')),
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("ALTER TABLE sales ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users(id)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_sales_user_date ON sales(user_id, sale_date)")
            cur.execute("SELECT COUNT(*) AS total FROM users")
            user_count = cur.fetchone()["total"]
            if user_count == 0:
                admin_username = os.getenv("ADMIN_USERNAME", "admin").strip()
                admin_password = os.getenv("ADMIN_PASSWORD", "")
                if not admin_password or not admin_username:
                    raise RuntimeError("Set ADMIN_USERNAME and ADMIN_PASSWORD in your .env file before the first authenticated startup")
                cur.execute("""
                    INSERT INTO users (username, password_hash, role)
                    VALUES (%s, %s, 'admin')
                    ON CONFLICT (username) DO NOTHING
                """, (admin_username, generate_password_hash(admin_password)))


# -----------------------------------------
# HELPER FUNCTIONS
# -----------------------------------------

def get_json():
    return request.get_json(silent=True) or {}


def sale_to_json(sale):
    sale["total_amount"] = float(sale["total_amount"])
    return sale


# -----------------------------------------
# HOME PAGE
# -----------------------------------------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/login", methods=["POST"])
def login():
    data = get_json()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    if not username or not password:
        return jsonify({"error": "Enter your username and password"}), 400
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, password_hash, role, is_active FROM users WHERE username = %s", (username,))
            user = cur.fetchone()
    if not user or not user["is_active"] or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password"}), 401
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["role"] = user["role"]
    return jsonify({"message": "Login successful", "user": {"id": user["id"], "username": user["username"], "role": user["role"]}})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully"})


@app.route("/api/me", methods=["GET"])
def current_user():
    if not session.get("user_id"):
        return jsonify({"user": None}), 200
    return jsonify({"user": {"id": session["user_id"], "username": session["username"], "role": session["role"]}})


@app.route("/api/users", methods=["GET"])
@role_required("admin")
def list_users():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, role, is_active, created_at FROM users ORDER BY id")
            rows = cur.fetchall()
    return jsonify(rows)


@app.route("/api/users", methods=["POST"])
@role_required("admin")
def create_user():
    data = get_json()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    role = str(data.get("role", "cashier")).lower()
    if len(username) < 3 or len(password) < 8 or role != "cashier":
        return jsonify({"error": "Enter a username (at least 3 characters) and password (at least 8 characters). Only Cashier accounts can be created here."}), 400
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, password_hash, role) VALUES (%s, %s, 'cashier') RETURNING id, username, role, is_active, created_at", (username, generate_password_hash(password)))
                user = cur.fetchone()
        return jsonify({"message": "Cashier account created", "user": user}), 201
    except psycopg.errors.UniqueViolation:
        return jsonify({"error": "That username is already in use"}), 409


@app.route("/api/users/<int:user_id>/status", methods=["PATCH"])
@role_required("admin")
def update_user_status(user_id):
    enabled = bool(get_json().get("is_active"))
    if user_id == session.get("user_id") and not enabled:
        return jsonify({"error": "You cannot deactivate your own account"}), 400
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT role, is_active FROM users WHERE id = %s FOR UPDATE", (user_id,))
            target = cur.fetchone()
            if not target:
                return jsonify({"error": "User not found"}), 404
            if target["role"] == "admin" and not enabled:
                cur.execute("SELECT COUNT(*) AS total FROM users WHERE role='admin' AND is_active=TRUE")
                if cur.fetchone()["total"] <= 1:
                    return jsonify({"error": "The last active Admin account cannot be deactivated"}), 400
            cur.execute("UPDATE users SET is_active=%s WHERE id=%s RETURNING id, username, role, is_active, created_at", (enabled, user_id))
            user = cur.fetchone()
    return jsonify({"message": "Account status updated", "user": user})


@app.route("/api/users/<int:user_id>/password", methods=["PATCH"])
@role_required("admin")
def reset_user_password(user_id):
    password = str(get_json().get("password", ""))
    if len(password) < 8:
        return jsonify({"error": "Password must contain at least 8 characters"}), 400
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET password_hash=%s WHERE id=%s RETURNING id, username", (generate_password_hash(password), user_id))
            user = cur.fetchone()
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"message": "Password reset successfully", "user": user})


@app.route("/api/reports/summary", methods=["GET"])
@role_required("admin")
def reports_summary():
    from datetime import date, timedelta
    try:
        end_date = date.fromisoformat(request.args.get("end_date") or date.today().isoformat())
        start_date = date.fromisoformat(request.args.get("start_date") or (end_date - timedelta(days=6)).isoformat())
        if start_date > end_date or (end_date - start_date).days > 366:
            raise ValueError()
    except ValueError:
        return jsonify({"error": "Choose a valid date range of no more than 367 days"}), 400
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*) AS transactions, COALESCE(SUM(total_amount),0) AS revenue,
                       COALESCE(AVG(total_amount),0) AS average_sale
                FROM sales WHERE sale_date >= %s AND sale_date < %s + INTERVAL '1 day'
            """, (start_date, end_date))
            totals = cur.fetchone()
            cur.execute("""
                SELECT p.name, p.sku, SUM(si.quantity)::INTEGER AS quantity_sold,
                       SUM(si.subtotal) AS revenue
                FROM sale_items si JOIN sales s ON s.id=si.sale_id
                JOIN products p ON p.id=si.product_id
                WHERE s.sale_date >= %s AND s.sale_date < %s + INTERVAL '1 day'
                GROUP BY p.id, p.name, p.sku ORDER BY quantity_sold DESC, revenue DESC LIMIT 10
            """, (start_date, end_date))
            best_sellers = cur.fetchall()
            cur.execute("""
                SELECT sale_date::date AS day, COUNT(*)::INTEGER AS transactions,
                       COALESCE(SUM(total_amount),0) AS revenue
                FROM sales WHERE sale_date >= %s AND sale_date < %s + INTERVAL '1 day'
                GROUP BY sale_date::date ORDER BY day
            """, (start_date, end_date))
            daily = cur.fetchall()
            cur.execute("""
                SELECT COUNT(*)::INTEGER AS product_count,
                       COALESCE(SUM(stock_quantity),0)::INTEGER AS stock_units,
                       COALESCE(SUM(price * stock_quantity),0) AS inventory_value,
                       COUNT(*) FILTER (WHERE stock_quantity <= 10)::INTEGER AS low_stock_count,
                       COUNT(*) FILTER (WHERE stock_quantity = 0)::INTEGER AS out_of_stock_count
                FROM products
            """)
            inventory = cur.fetchone()
            cur.execute("SELECT name, sku, stock_quantity FROM products WHERE stock_quantity <= 10 ORDER BY stock_quantity, name")
            low_stock = cur.fetchall()
    return jsonify({
        "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
        "totals": {"transactions": int(totals["transactions"]), "revenue": float(totals["revenue"]), "average_sale": float(totals["average_sale"])},
        "best_sellers": [{**x, "revenue": float(x["revenue"])} for x in best_sellers],
        "daily_sales": [{**x, "day": x["day"].isoformat(), "revenue": float(x["revenue"])} for x in daily],
        "inventory": {**inventory, "inventory_value": float(inventory["inventory_value"])},
        "low_stock": low_stock
    })


# -----------------------------------------
# DATABASE HEALTH CHECK
# -----------------------------------------

@app.route("/api/health", methods=["GET"])
def health():
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")

        return jsonify({
            "application": "FreshMart",
            "database": "connected",
            "message": "FreshMart API and PostgreSQL are working successfully",
            "status": "running"
        }), 200

    except Exception as error:
        return jsonify({
            "application": "FreshMart",
            "database": "disconnected",
            "message": str(error),
            "status": "error"
        }), 500


# =========================================
# PRODUCT MANAGEMENT
# =========================================

@app.route("/api/products", methods=["GET"])
@login_required
def get_products():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT p.*, s.name AS supplier_name
                FROM products p
                LEFT JOIN suppliers s ON p.supplier_id = s.id
                ORDER BY p.id DESC
            """)
            products = cur.fetchall()

    return jsonify(products)


@app.route("/api/products", methods=["POST"])
@role_required("admin")
def add_product():
    data = get_json()

    name = data.get("name")
    sku = data.get("sku")
    price = data.get("price")
    stock_quantity = data.get("stock_quantity", 0)
    supplier_id = data.get("supplier_id")

    if not name or not sku or price is None:
        return jsonify({"error": "Name, SKU and price are required"}), 400

    try:
        price = Decimal(str(price))
        stock_quantity = int(stock_quantity)

        if price < 0 or stock_quantity < 0:
            raise ValueError()

        if supplier_id in ("", None):
            supplier_id = None
        else:
            supplier_id = int(supplier_id)

        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO products
                    (name, sku, price, stock_quantity, supplier_id)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING *
                """, (
                    name.strip(),
                    sku.strip(),
                    price,
                    stock_quantity,
                    supplier_id
                ))
                product = cur.fetchone()

        return jsonify({
            "message": "Product added successfully",
            "product": product
        }), 201

    except UniqueViolation:
        return jsonify({"error": "A product with this SKU already exists"}), 409

    except (ValueError, TypeError, InvalidOperation):
        return jsonify({"error": "Invalid product information"}), 400

    except ForeignKeyViolation:
        return jsonify({"error": "Selected supplier does not exist"}), 400


@app.route("/api/products/<int:product_id>", methods=["PUT"])
@role_required("admin")
def update_product(product_id):
    data = get_json()

    try:
        price = Decimal(str(data.get("price")))
        stock_quantity = int(data.get("stock_quantity"))

        if price < 0 or stock_quantity < 0:
            raise ValueError()

        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE products
                    SET name = %s,
                        sku = %s,
                        price = %s,
                        stock_quantity = %s,
                        supplier_id = %s
                    WHERE id = %s
                    RETURNING *
                """, (
                    data.get("name"),
                    data.get("sku"),
                    price,
                    stock_quantity,
                    data.get("supplier_id") or None,
                    product_id
                ))

                product = cur.fetchone()

                if not product:
                    return jsonify({"error": "Product not found"}), 404

        return jsonify({
            "message": "Product updated successfully",
            "product": product
        })

    except UniqueViolation:
        return jsonify({"error": "A product with this SKU already exists"}), 409

    except (ValueError, TypeError, InvalidOperation):
        return jsonify({"error": "Invalid product information"}), 400

    except ForeignKeyViolation:
        return jsonify({"error": "Selected supplier does not exist"}), 400


@app.route("/api/products/<int:product_id>", methods=["DELETE"])
@role_required("admin")
def delete_product(product_id):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM products WHERE id = %s RETURNING id",
                    (product_id,)
                )
                deleted = cur.fetchone()

                if not deleted:
                    return jsonify({"error": "Product not found"}), 404

        return jsonify({"message": "Product deleted successfully"})

    except ForeignKeyViolation:
        return jsonify({
            "error": "This product is already used in sales or stock records and cannot be deleted"
        }), 409


# -----------------------------------------
# LOW STOCK ALERTS
# -----------------------------------------

@app.route("/api/low-stock", methods=["GET"])
@login_required
def low_stock():
    threshold = 10

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name, sku, price, stock_quantity
                FROM products
                WHERE stock_quantity <= %s
                ORDER BY stock_quantity ASC
            """, (threshold,))

            products = cur.fetchall()

    return jsonify({
        "message": "Low stock check completed",
        "threshold": threshold,
        "count": len(products),
        "products": products
    })


# =========================================
# SUPPLIER MANAGEMENT
# =========================================

@app.route("/api/suppliers", methods=["GET"])
@login_required
def get_suppliers():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM suppliers ORDER BY id DESC")
            suppliers = cur.fetchall()

    return jsonify(suppliers)


@app.route("/api/suppliers", methods=["POST"])
@role_required("admin")
def add_supplier():
    data = get_json()

    name = data.get("name")
    email = data.get("email")

    if not name or not email:
        return jsonify({"error": "Supplier name and email are required"}), 400

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO suppliers (name, email, phone, address)
                    VALUES (%s, %s, %s, %s)
                    RETURNING *
                """, (
                    name,
                    email,
                    data.get("phone"),
                    data.get("address")
                ))

                supplier = cur.fetchone()

        return jsonify({
            "message": "Supplier added successfully",
            "supplier": supplier
        }), 201

    except UniqueViolation:
        return jsonify({"error": "Supplier email already exists"}), 409


@app.route("/api/suppliers/<int:supplier_id>", methods=["PUT"])
@role_required("admin")
def update_supplier(supplier_id):
    data = get_json()

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE suppliers
                    SET name = %s,
                        email = %s,
                        phone = %s,
                        address = %s
                    WHERE id = %s
                    RETURNING *
                """, (
                    data.get("name"),
                    data.get("email"),
                    data.get("phone"),
                    data.get("address"),
                    supplier_id
                ))

                supplier = cur.fetchone()

                if not supplier:
                    return jsonify({"error": "Supplier not found"}), 404

        return jsonify({
            "message": "Supplier updated successfully",
            "supplier": supplier
        })

    except UniqueViolation:
        return jsonify({"error": "Supplier email already exists"}), 409


@app.route("/api/suppliers/<int:supplier_id>", methods=["DELETE"])
@role_required("admin")
def delete_supplier(supplier_id):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM suppliers WHERE id = %s RETURNING id",
                    (supplier_id,)
                )
                deleted = cur.fetchone()

                if not deleted:
                    return jsonify({"error": "Supplier not found"}), 404

        return jsonify({"message": "Supplier deleted successfully"})

    except ForeignKeyViolation:
        return jsonify({
            "error": "This supplier is assigned to products or stock receipts and cannot be deleted"
        }), 409


# =========================================
# STOCK RESTOCKING
# =========================================

@app.route("/api/restock", methods=["POST"])
@role_required("admin")
def restock_product():
    data = get_json()

    try:
        product_id = int(data.get("product_id"))
        supplier_id = int(data.get("supplier_id"))
        quantity = int(data.get("quantity"))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Valid product, supplier and quantity are required"
        }), 400

    notes = data.get("notes", "")

    if quantity <= 0:
        return jsonify({"error": "Quantity must be greater than zero"}), 400

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, name, stock_quantity, supplier_id
                FROM products
                WHERE id = %s
                FOR UPDATE
            """, (product_id,))

            product = cur.fetchone()

            if not product:
                return jsonify({"error": "Product not found"}), 404

            if product["supplier_id"] != supplier_id:
                return jsonify({
                    "error": "Selected supplier is not assigned to this product"
                }), 400

            cur.execute(
                "SELECT id FROM suppliers WHERE id = %s",
                (supplier_id,)
            )

            if not cur.fetchone():
                return jsonify({"error": "Supplier not found"}), 404

            previous_stock = product["stock_quantity"]
            new_stock = previous_stock + quantity

            cur.execute("""
                UPDATE products
                SET stock_quantity = %s
                WHERE id = %s
            """, (new_stock, product_id))

            cur.execute("""
                INSERT INTO stock_receipts
                (product_id, supplier_id, quantity, notes)
                VALUES (%s, %s, %s, %s)
                RETURNING *
            """, (product_id, supplier_id, quantity, notes))

            receipt = cur.fetchone()

    return jsonify({
        "message": "Stock received successfully",
        "product_name": product["name"],
        "previous_stock": previous_stock,
        "quantity_received": quantity,
        "new_stock": new_stock,
        "receipt": receipt
    }), 201


@app.route("/api/stock-receipts", methods=["GET"])
@role_required("admin")
def get_stock_receipts():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    r.id,
                    r.quantity,
                    r.notes,
                    r.received_at,
                    p.name AS product_name,
                    p.sku,
                    s.name AS supplier_name
                FROM stock_receipts r
                JOIN products p ON r.product_id = p.id
                JOIN suppliers s ON r.supplier_id = s.id
                ORDER BY r.id DESC
            """)

            receipts = cur.fetchall()

    return jsonify(receipts)


# =========================================
# CUSTOMER MANAGEMENT
# =========================================

@app.route("/api/customers", methods=["GET"])
@login_required
def get_customers():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT *
                FROM customers
                ORDER BY id DESC
            """)

            customers = cur.fetchall()

    return jsonify(customers)


@app.route("/api/customers", methods=["POST"])
@login_required
def add_customer():
    data = get_json()

    name = data.get("name")
    email = data.get("email")

    if not name or not email:
        return jsonify({
            "error": "Customer name and email are required"
        }), 400

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO customers (name, email, phone)
                    VALUES (%s, %s, %s)
                    RETURNING *
                """, (
                    name,
                    email,
                    data.get("phone")
                ))

                customer = cur.fetchone()

        return jsonify({
            "message": "Customer registered successfully",
            "customer": customer
        }), 201

    except UniqueViolation:
        return jsonify({
            "error": "A customer with this email already exists"
        }), 409


@app.route("/api/customers/<int:customer_id>", methods=["PUT"])
@role_required("admin")
def update_customer(customer_id):
    data = get_json()

    name = data.get("name")
    email = data.get("email")

    if not name or not email:
        return jsonify({
            "error": "Customer name and email are required"
        }), 400

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE customers
                    SET name = %s,
                        email = %s,
                        phone = %s
                    WHERE id = %s
                    RETURNING *
                """, (
                    name,
                    email,
                    data.get("phone"),
                    customer_id
                ))

                customer = cur.fetchone()

                if not customer:
                    return jsonify({"error": "Customer not found"}), 404

        return jsonify({
            "message": "Customer updated successfully",
            "customer": customer
        })

    except UniqueViolation:
        return jsonify({
            "error": "Another customer already uses this email"
        }), 409


@app.route("/api/customers/<int:customer_id>", methods=["DELETE"])
@role_required("admin")
def delete_customer(customer_id):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    DELETE FROM customers
                    WHERE id = %s
                    RETURNING id
                """, (customer_id,))

                deleted = cur.fetchone()

                if not deleted:
                    return jsonify({"error": "Customer not found"}), 404

        return jsonify({
            "message": "Customer deleted successfully"
        })

    except ForeignKeyViolation:
        return jsonify({
            "error": "This customer has sales records and cannot be deleted"
        }), 409


# -----------------------------------------
# CUSTOMER LOYALTY POINTS
# -----------------------------------------

@app.route("/api/customers/<int:customer_id>/loyalty", methods=["POST"])
@role_required("admin")
def add_loyalty_points(customer_id):
    data = get_json()

    try:
        points = int(data.get("points"))
    except (ValueError, TypeError):
        return jsonify({
            "error": "Enter a valid number of loyalty points"
        }), 400

    if points <= 0:
        return jsonify({
            "error": "Loyalty points must be greater than zero"
        }), 400

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE customers
                SET loyalty_points = loyalty_points + %s
                WHERE id = %s
                RETURNING *
            """, (points, customer_id))

            customer = cur.fetchone()

            if not customer:
                return jsonify({"error": "Customer not found"}), 404

    return jsonify({
        "message": "Loyalty points added successfully",
        "customer": customer,
        "points_added": points,
        "total_loyalty_points": customer["loyalty_points"]
    })


# =========================================
# POINT OF SALE (POS)
# =========================================

@app.route("/api/sales", methods=["GET"])
@login_required
def get_sales():
    """Return the latest sales transactions."""

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            if session.get("role") == "admin":
                cur.execute("""
                    SELECT s.id, s.total_amount, s.sale_date, s.customer_id,
                           COALESCE(c.name, 'Walk-in Customer') AS customer_name,
                           COUNT(si.id) AS item_count
                    FROM sales s LEFT JOIN customers c ON c.id=s.customer_id
                    LEFT JOIN sale_items si ON si.sale_id=s.id
                    GROUP BY s.id, c.name ORDER BY s.sale_date DESC, s.id DESC
                """)
            else:
                cur.execute("""
                    SELECT s.id, s.total_amount, s.sale_date, s.customer_id,
                           COALESCE(c.name, 'Walk-in Customer') AS customer_name,
                           COUNT(si.id) AS item_count
                    FROM sales s LEFT JOIN customers c ON c.id=s.customer_id
                    LEFT JOIN sale_items si ON si.sale_id=s.id
                    WHERE s.user_id=%s GROUP BY s.id, c.name
                    ORDER BY s.sale_date DESC, s.id DESC
                """, (session["user_id"],))

            sales = cur.fetchall()

    for sale in sales:
        sale["total_amount"] = float(sale["total_amount"])

    return jsonify(sales)


@app.route("/api/sales", methods=["POST"])
@login_required
def create_sale():
    """
    Create a sale, save its items and deduct inventory.
    The whole operation is committed as one database transaction.
    """

    data = get_json()
    items = data.get("items")
    customer_id = data.get("customer_id")

    if not isinstance(items, list) or not items:
        return jsonify({
            "error": "Add at least one product to the cart"
        }), 400

    if customer_id in ("", None):
        customer_id = None
    else:
        try:
            customer_id = int(customer_id)
            if customer_id <= 0:
                raise ValueError()
        except (ValueError, TypeError):
            return jsonify({"error": "Invalid customer selection"}), 400

    quantities = {}

    try:
        for item in items:
            product_id = int(item.get("product_id"))
            quantity = int(item.get("quantity"))

            if product_id <= 0 or quantity <= 0:
                raise ValueError()

            quantities[product_id] = (
                quantities.get(product_id, 0) + quantity
            )

    except (ValueError, TypeError, AttributeError):
        return jsonify({
            "error": "Every cart item must have a valid product and quantity"
        }), 400

    product_ids = sorted(quantities.keys())

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:

                if customer_id is not None:
                    cur.execute("""
                        SELECT id, name
                        FROM customers
                        WHERE id = %s
                        FOR UPDATE
                    """, (customer_id,))

                    customer = cur.fetchone()

                    if not customer:
                        return jsonify({"error": "Customer not found"}), 404

                cur.execute("""
                    SELECT id, name, sku, price, stock_quantity
                    FROM products
                    WHERE id = ANY(%s)
                    ORDER BY id
                    FOR UPDATE
                """, (product_ids,))

                products = cur.fetchall()
                product_map = {
                    product["id"]: product for product in products
                }

                if len(product_map) != len(product_ids):
                    return jsonify({
                        "error": "One or more selected products do not exist"
                    }), 404

                total_amount = Decimal("0.00")
                sale_lines = []

                for product_id in product_ids:
                    product = product_map[product_id]
                    quantity = quantities[product_id]

                    if product["stock_quantity"] < quantity:
                        return jsonify({
                            "error": (
                                f"Insufficient stock for {product['name']}. "
                                f"Available: {product['stock_quantity']}; "
                                f"requested: {quantity}."
                            )
                        }), 400

                    unit_price = Decimal(str(product["price"]))
                    subtotal = unit_price * quantity
                    total_amount += subtotal

                    sale_lines.append({
                        "product_id": product_id,
                        "name": product["name"],
                        "sku": product["sku"],
                        "quantity": quantity,
                        "unit_price": unit_price,
                        "subtotal": subtotal
                    })

                cur.execute("""
                    INSERT INTO sales (customer_id, total_amount, user_id)
                    VALUES (%s, %s, %s)
                    RETURNING id, customer_id, total_amount, sale_date
                """, (customer_id, total_amount, session["user_id"]))

                sale = cur.fetchone()
                sale_id = sale["id"]

                for line in sale_lines:
                    cur.execute("""
                        INSERT INTO sale_items
                        (sale_id, product_id, quantity, unit_price, subtotal)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        sale_id,
                        line["product_id"],
                        line["quantity"],
                        line["unit_price"],
                        line["subtotal"]
                    ))

                    cur.execute("""
                        UPDATE products
                        SET stock_quantity = stock_quantity - %s
                        WHERE id = %s
                    """, (
                        line["quantity"],
                        line["product_id"]
                    ))

                points_awarded = 0

                if customer_id is not None:
                    points_awarded = int(total_amount // Decimal("1000"))

                    if points_awarded > 0:
                        cur.execute("""
                            UPDATE customers
                            SET loyalty_points = loyalty_points + %s
                            WHERE id = %s
                        """, (points_awarded, customer_id))

        return jsonify({
            "message": "Sale completed successfully",
            "sale": {
                "id": sale_id,
                "customer_id": customer_id,
                "total_amount": float(total_amount),
                "sale_date": sale["sale_date"].isoformat()
            },
            "items": [
                {
                    "product_id": line["product_id"],
                    "name": line["name"],
                    "sku": line["sku"],
                    "quantity": line["quantity"],
                    "unit_price": float(line["unit_price"]),
                    "subtotal": float(line["subtotal"])
                }
                for line in sale_lines
            ],
            "points_awarded": points_awarded
        }), 201

    except Exception as error:
        app.logger.exception("Sale checkout failed")
        return jsonify({
            "error": "The sale could not be completed. Please try again or contact the administrator."
        }), 500


@app.route("/api/sales/<int:sale_id>", methods=["GET"])
@login_required
def get_sale_details(sale_id):
    """Return a sale and its receipt details."""

    with get_db_connection() as conn:
        with conn.cursor() as cur:

            cur.execute("""
                SELECT
                    s.id,
                    s.customer_id,
                    s.total_amount,
                    s.sale_date,
                    s.user_id,
                    COALESCE(c.name, 'Walk-in Customer') AS customer_name,
                    c.email AS customer_email,
                    c.phone AS customer_phone
                FROM sales s
                LEFT JOIN customers c ON c.id = s.customer_id
                WHERE s.id = %s
            """, (sale_id,))

            sale = cur.fetchone()

            if not sale:
                return jsonify({"error": "Sale not found"}), 404
            if session.get("role") != "admin" and sale["user_id"] != session.get("user_id"):
                return jsonify({"error": "You do not have permission to view this sale"}), 403

            cur.execute("""
                SELECT
                    si.product_id,
                    p.name AS product_name,
                    p.sku,
                    si.quantity,
                    si.unit_price,
                    si.subtotal
                FROM sale_items si
                JOIN products p ON p.id = si.product_id
                WHERE si.sale_id = %s
                ORDER BY si.id
            """, (sale_id,))

            items = cur.fetchall()

    sale["total_amount"] = float(sale["total_amount"])

    for item in items:
        item["unit_price"] = float(item["unit_price"])
        item["subtotal"] = float(item["subtotal"])

    return jsonify({
        "sale": sale,
        "items": items
    })


# =========================================
# START APPLICATION
# =========================================

if __name__ == "__main__":
    if not app.secret_key:
        raise RuntimeError("FLASK_SECRET_KEY must be set in the environment before starting FreshMart")
    create_tables()
    print("FreshMart database tables are ready.")
    print("Starting FreshMart application...")
    app.run(host="0.0.0.0", port=int(os.getenv("APP_PORT", "5000")), debug=False)
