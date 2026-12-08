import argparse
import random
import sqlite3
from datetime import date, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app import create_app
from app.db import get_db


CATEGORIES = {
    "Produce": ["Apples", "Bananas", "Spinach", "Tomatoes", "Potatoes", "Onions"],
    "Dairy": ["Milk", "Curd", "Paneer", "Butter", "Cheese", "Yogurt"],
    "Bakery": ["Bread", "Buns", "Rusk", "Cookies", "Cake", "Muffins"],
    "Pantry": ["Rice", "Lentils", "Flour", "Sugar", "Tea", "Spices"],
    "Beverages": ["Juice", "Coffee", "Green Tea", "Lemonade", "Water", "Cocoa"],
}


def create_sample_data(db, rng, today=None):
    today = today or date.today()
    existing = db.execute(
        "SELECT (SELECT COUNT(*) FROM products) AS products, "
        "(SELECT COUNT(*) FROM sales) AS sales"
    ).fetchone()
    if existing["products"] or existing["sales"]:
        raise ValueError("The database already contains products or sales; refusing to duplicate sample data.")

    users = db.execute("SELECT user_id FROM users ORDER BY user_id").fetchall()
    if not users:
        raise ValueError("Create an admin or cashier account before generating sample sales.")
    user_ids = [user["user_id"] for user in users]

    products = []
    for index in range(60):
        category = list(CATEGORIES)[index % len(CATEGORIES)]
        base_name = CATEGORIES[category][index % len(CATEGORIES[category])]
        suffix = index // len(CATEGORIES[category]) + 1
        name = f"{base_name} {suffix}"
        if index < 5:
            stock_qty = 0
        else:
            stock_qty = rng.randint(250, 500)
        reorder_level = rng.randint(8, 24)
        expiry_date = None
        if 5 <= index < 10:
            expiry_date = (today + timedelta(days=(index - 4) * 3)).isoformat()
        price = Decimal(rng.randint(20, 800)) + Decimal("0.50")
        cursor = db.execute(
            """
            INSERT INTO products
                (name, category, unit_price, stock_qty, reorder_level, expiry_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, category, str(price), stock_qty, reorder_level, expiry_date),
        )
        products.append(
            {
                "product_id": cursor.lastrowid,
                "name": name,
                "price": price,
                "stock_qty": stock_qty,
            }
        )

    sellable = products[5:]
    first_day = today - timedelta(days=179)
    for _ in range(600):
        sale_day = first_day + timedelta(days=rng.randrange(180))
        sale_time = time(rng.randrange(8, 22), rng.randrange(60), rng.randrange(60))
        line_count = rng.randint(1, 4)
        selection = rng.sample(sellable, line_count)
        lines = []
        subtotal = Decimal("0.00")
        for product in selection:
            quantity = rng.randint(1, 3)
            if quantity > product["stock_qty"]:
                continue
            lines.append((product, quantity))
            subtotal += product["price"] * quantity
        if not lines:
            continue

        discount_percent = Decimal(rng.choice([0, 0, 0, 5, 10, 15, 20]))
        discount_amount = (subtotal * discount_percent / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_amount = subtotal - discount_amount
        cursor = db.execute(
            """
            INSERT INTO sales
                (sale_date, sale_time, user_id, discount_amount, total_amount)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                sale_day.isoformat(),
                sale_time.isoformat(),
                rng.choice(user_ids),
                str(discount_amount),
                str(total_amount),
            ),
        )
        for product, quantity in lines:
            db.execute(
                """
                INSERT INTO sale_items (sale_id, product_id, quantity, price)
                VALUES (?, ?, ?, ?)
                """,
                (cursor.lastrowid, product["product_id"], quantity, str(product["price"])),
            )
            product["stock_qty"] -= quantity
            db.execute(
                "UPDATE products SET stock_qty = ? WHERE product_id = ?",
                (product["stock_qty"], product["product_id"]),
            )

    counts = db.execute(
        "SELECT (SELECT COUNT(*) FROM products) AS products, "
        "(SELECT COUNT(*) FROM sales) AS sales"
    ).fetchone()
    return counts["products"], counts["sales"]


def main():
    parser = argparse.ArgumentParser(description="Generate GreenLeaf sample inventory and sales.")
    parser.add_argument("--seed", type=int, default=2026, help="Random seed for repeatable sample data.")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        db = get_db()
        try:
            with db:
                product_count, sale_count = create_sample_data(db, random.Random(args.seed))
        except (sqlite3.Error, ValueError) as error:
            raise SystemExit(f"Could not generate sample data: {error}") from error
    print(f"Generated {product_count} products and {sale_count} sales.")


if __name__ == "__main__":
    main()
