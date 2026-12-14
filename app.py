
import os
from decimal import Decimal, InvalidOperation

import psycopg
from psycopg.rows import dict_row
from psycopg.errors import UniqueViolation, ForeignKeyViolation
from flask import Flask, render_template, jsonify, request

app = Flask(__name__)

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
def get_suppliers():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM suppliers ORDER BY id DESC")
            suppliers = cur.fetchall()

    return jsonify(suppliers)


@app.route("/api/suppliers", methods=["POST"])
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
def get_sales():
    """Return the latest sales transactions."""

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    s.id,
                    s.total_amount,
                    s.sale_date,
                    s.customer_id,
                    COALESCE(c.name, 'Walk-in Customer') AS customer_name,
                    COUNT(si.id) AS item_count
                FROM sales s
                LEFT JOIN customers c ON c.id = s.customer_id
                LEFT JOIN sale_items si ON si.sale_id = s.id
                GROUP BY s.id, c.name
                ORDER BY s.sale_date DESC, s.id DESC
            """)

            sales = cur.fetchall()

    for sale in sales:
        sale["total_amount"] = float(sale["total_amount"])

    return jsonify(sales)


@app.route("/api/sales", methods=["POST"])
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
                    INSERT INTO sales (customer_id, total_amount)
                    VALUES (%s, %s)
                    RETURNING id, customer_id, total_amount, sale_date
                """, (customer_id, total_amount))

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
            "error": "The sale could not be completed. " + str(error)
        }), 500


@app.route("/api/sales/<int:sale_id>", methods=["GET"])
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
    create_tables()
    print("FreshMart database tables are ready.")
    print("Starting FreshMart application...")
    app.run(host="0.0.0.0", port=5000, debug=False)
