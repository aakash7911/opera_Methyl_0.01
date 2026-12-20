import sqlite3
from datetime import datetime

DB_NAME = "marathi_store.db"

def get_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sku TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        price REAL NOT NULL CHECK(price >= 0),
        stock INTEGER NOT NULL CHECK(stock >= 0),
        min_stock INTEGER NOT NULL DEFAULT 5
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL,
        total_amount REAL NOT NULL,
        created_at TEXT NOT NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS bill_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL CHECK(quantity > 0),
        unit_price REAL NOT NULL,
        line_total REAL NOT NULL,
        FOREIGN KEY (bill_id) REFERENCES bills(id),
        FOREIGN KEY (product_id) REFERENCES products(id)
    )
    """)

    conn.commit()
    conn.close()

def add_product(sku: str, name: str, category: str, price: float, stock: int, min_stock: int = 5):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO products (sku, name, category, price, stock, min_stock)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (sku.strip(), name.strip(), category.strip(), price, stock, min_stock),
    )
    conn.commit()
    conn.close()

def list_products():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM products ORDER BY id ASC")
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_low_stock_products():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM products WHERE stock <= min_stock ORDER BY stock ASC")
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_stock(sku: str, delta: int):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT stock FROM products WHERE sku = ?", (sku.strip(),))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise ValueError(f"SKU '{sku}' सापडला नाही.")
    new_stock = row["stock"] + delta
    if new_stock < 0:
        conn.close()
        raise ValueError(f"अपर्याप्त स्टॉक: उपलब्ध {row['stock']}, आवश्यक {abs(delta)}.")
    cur.execute("UPDATE products SET stock = ? WHERE sku = ?", (new_stock, sku.strip()))
    conn.commit()
    conn.close()
    return new_stock

def create_bill(customer_name: str, items: list[tuple[str, int]]):
    """
    items: [(sku, quantity), ...]
    """
    if not items:
        raise ValueError("बिलासाठी किमान एक वस्तू आवश्यक आहे.")

    conn = get_connection()
    cur = conn.cursor()
    try:
        resolved = []
        total_amount = 0.0

        for sku, qty in items:
            if qty <= 0:
                raise ValueError(f"'{sku}' साठी प्रमाण शून्यापेक्षा जास्त असावे.")
            cur.execute("SELECT * FROM products WHERE sku = ?", (sku.strip(),))
            prod = cur.fetchone()
            if not prod:
                raise ValueError(f"उत्पादन SKU '{sku}' सापडले नाही.")
            if prod["stock"] < qty:
                raise ValueError(
                    f"'{prod['name']}' साठी पुरेसा स्टॉक नाही (उपलब्ध: {prod['stock']}, हवे: {qty})."
                )
            unit_price = float(prod["price"])
            line_total = round(unit_price * qty, 2)
            total_amount = round(total_amount + line_total, 2)
            resolved.append((prod["id"], prod["sku"], prod["name"], qty, unit_price, line_total))

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            "INSERT INTO bills (customer_name, total_amount, created_at) VALUES (?, ?, ?)",
            (customer_name.strip() or "ग्राहक", total_amount, now_str),
        )
        bill_id = cur.lastrowid

        for prod_id, _, _, qty, unit_price, line_total in resolved:
            cur.execute(
                """
                INSERT INTO bill_items (bill_id, product_id, quantity, unit_price, line_total)
                VALUES (?, ?, ?, ?, ?)
                """,
                (bill_id, prod_id, qty, unit_price, line_total),
            )
            cur.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ?",
                (qty, prod_id),
            )

        conn.commit()
        return {
            "bill_id": bill_id,
            "customer_name": customer_name.strip() or "ग्राहक",
            "created_at": now_str,
            "items": [
                {
                    "sku": sku,
                    "name": name,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "line_total": line_total,
                }
                for _, sku, name, qty, unit_price, line_total in resolved
            ],
            "total_amount": total_amount,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
