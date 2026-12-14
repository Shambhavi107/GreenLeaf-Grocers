from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.utils.formatting import to_money


def create_sale(db, user_id, product_ids, quantities, discount_percent):
    if len(product_ids) != len(quantities) or not product_ids:
        raise ValueError("Add at least one product to the bill.")

    try:
        discount_percent = Decimal(str(discount_percent))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid discount percentage.") from None
    if not discount_percent.is_finite() or not Decimal("0") <= discount_percent <= Decimal("100"):
        raise ValueError("Discount must be between 0% and 100%.")

    requested = {}
    for raw_product_id, raw_quantity in zip(product_ids, quantities):
        try:
            product_id = int(raw_product_id)
            quantity = int(raw_quantity)
        except (TypeError, ValueError):
            raise ValueError("Choose a valid product and whole-number quantity.") from None
        if product_id <= 0 or quantity <= 0:
            raise ValueError("Product quantities must be positive whole numbers.")
        requested[product_id] = requested.get(product_id, 0) + quantity

    timestamp = datetime.now().astimezone()
    sale_date = timestamp.date().isoformat()
    sale_time = timestamp.strftime("%H:%M:%S")
    subtotal = Decimal("0.00")
    lines = []

    db.execute("BEGIN IMMEDIATE")
    with db:
        active_user = db.execute(
            "SELECT 1 FROM users WHERE user_id = ? AND is_active = 1",
            (user_id,),
        ).fetchone()
        if active_user is None:
            raise ValueError("Your account is no longer active.")

        for product_id, quantity in requested.items():
            product = db.execute(
                """
                SELECT product_id, name, unit_price, stock_qty
                FROM products
                WHERE product_id = ? AND is_active = 1
                """,
                (product_id,),
            ).fetchone()
            if product is None:
                raise ValueError("One of the selected products is no longer available.")
            if quantity > product["stock_qty"]:
                raise ValueError(
                    f"Not enough stock for {product['name']}. "
                    f"Available: {product['stock_qty']}."
                )
            price = to_money(product["unit_price"])
            subtotal += price * quantity
            lines.append((product, quantity, price))

        discount_amount = (subtotal * discount_percent / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_amount = (subtotal - discount_amount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        cursor = db.execute(
            """
            INSERT INTO sales
                (sale_date, sale_time, user_id, discount_amount, total_amount)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                sale_date,
                sale_time,
                user_id,
                str(discount_amount),
                str(total_amount),
            ),
        )
        sale_id = cursor.lastrowid

        for product, quantity, price in lines:
            db.execute(
                """
                INSERT INTO sale_items (sale_id, product_id, quantity, price)
                VALUES (?, ?, ?, ?)
                """,
                (sale_id, product["product_id"], quantity, str(price)),
            )
            db.execute(
                """
                UPDATE products SET stock_qty = stock_qty - ?
                WHERE product_id = ? AND stock_qty >= ?
                """,
                (quantity, product["product_id"], quantity),
            )

    return sale_id
