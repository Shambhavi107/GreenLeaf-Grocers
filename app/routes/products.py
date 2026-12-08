import csv
import io
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.db import get_db
from app.routes.auth import roles_required
from app.utils.formatting import to_money

products_bp = Blueprint("products", __name__, url_prefix="/products")
CSV_COLUMNS = ("name", "category", "unit_price", "stock_qty", "reorder_level", "expiry_date")


def validate_product(form):
    name = (form.get("name") or "").strip()
    category = (form.get("category") or "").strip()
    if not name or not category:
        raise ValueError("Product name and category are required.")

    try:
        price = to_money(form.get("unit_price") or "")
    except ValueError as error:
        raise ValueError("Enter a valid unit price.") from error
    if price < 0:
        raise ValueError("Unit price cannot be negative.")

    values = {}
    for field, label in (("stock_qty", "Stock quantity"), ("reorder_level", "Reorder level")):
        raw_value = (form.get(field) or "").strip()
        try:
            parsed = int(raw_value)
        except ValueError as error:
            raise ValueError(f"{label} must be a whole number.") from error
        if parsed < 0:
            raise ValueError(f"{label} cannot be negative.")
        values[field] = parsed

    expiry_date = (form.get("expiry_date") or "").strip() or None
    if expiry_date:
        try:
            date.fromisoformat(expiry_date)
        except ValueError as error:
            raise ValueError("Enter a valid expiry date (YYYY-MM-DD).") from error

    values.update(name=name, category=category, unit_price=str(price), expiry_date=expiry_date)
    return values


@products_bp.get("/")
@roles_required("admin")
def list_products():
    db = get_db()
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "active")
    stock_filter = request.args.get("stock", "")

    clauses = []
    parameters = []
    if status == "active":
        clauses.append("is_active = 1")
    elif status == "archived":
        clauses.append("is_active = 0")
    if query:
        clauses.append("(name LIKE ? OR category LIKE ?)")
        parameters.extend((f"%{query}%", f"%{query}%"))
    if stock_filter == "low":
        clauses.append("stock_qty < reorder_level")

    where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    products = db.execute(
        f"SELECT * FROM products {where_clause} ORDER BY name",
        parameters,
    ).fetchall()
    return render_template(
        "products/list.html",
        products=products,
        query=query,
        status=status,
        stock_filter=stock_filter,
    )


@products_bp.route("/new", methods=("GET", "POST"))
@roles_required("admin")
def create_product():
    if request.method == "POST":
        try:
            product = validate_product(request.form)
            db = get_db()
            db.execute(
                """
                INSERT INTO products
                    (name, category, unit_price, stock_qty, reorder_level, expiry_date)
                VALUES
                    (:name, :category, :unit_price, :stock_qty, :reorder_level, :expiry_date)
                """,
                product,
            )
            db.commit()
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Product added.", "success")
            return redirect(url_for("products.list_products"))

    return render_template("products/form.html", product=request.form, heading="Add product")


@products_bp.route("/<int:product_id>/edit", methods=("GET", "POST"))
@roles_required("admin")
def edit_product(product_id):
    db = get_db()
    product = db.execute(
        "SELECT * FROM products WHERE product_id = ?", (product_id,)
    ).fetchone()
    if product is None:
        flash("That product could not be found.", "danger")
        return redirect(url_for("products.list_products"))
    product = dict(product)

    if request.method == "POST":
        try:
            values = validate_product(request.form)
            db.execute(
                """
                UPDATE products
                SET name = :name, category = :category, unit_price = :unit_price,
                    stock_qty = :stock_qty, reorder_level = :reorder_level,
                    expiry_date = :expiry_date
                WHERE product_id = :product_id
                """,
                {**values, "product_id": product_id},
            )
            db.commit()
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Product updated.", "success")
            return redirect(url_for("products.list_products"))
        product = request.form

    return render_template("products/form.html", product=product, heading="Edit product")


@products_bp.post("/<int:product_id>/archive")
@roles_required("admin")
def archive_product(product_id):
    db = get_db()
    product = db.execute(
        "SELECT product_id, is_active FROM products WHERE product_id = ?",
        (product_id,),
    ).fetchone()
    if product is None:
        flash("That product could not be found.", "danger")
    else:
        db.execute(
            "UPDATE products SET is_active = 0 WHERE product_id = ?", (product_id,)
        )
        db.commit()
        flash("Product archived. Past sales will remain available.", "success")
    return redirect(url_for("products.list_products"))


@products_bp.post("/<int:product_id>/restore")
@roles_required("admin")
def restore_product(product_id):
    db = get_db()
    product = db.execute(
        "SELECT product_id FROM products WHERE product_id = ?", (product_id,)
    ).fetchone()
    if product is None:
        flash("That product could not be found.", "danger")
    else:
        db.execute(
            "UPDATE products SET is_active = 1 WHERE product_id = ?", (product_id,)
        )
        db.commit()
        flash("Product restored to the active list.", "success")
    return redirect(url_for("products.list_products", status="archived"))


@products_bp.route("/import", methods=("GET", "POST"))
@roles_required("admin")
def import_csv():
    if request.method == "POST":
        uploaded = request.files.get("file")
        if uploaded is None or not uploaded.filename:
            flash("Choose a CSV file to import.", "danger")
            return redirect(url_for("products.import_csv"))

        try:
            text = uploaded.stream.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            flash("The file must use UTF-8 text encoding.", "danger")
            return redirect(url_for("products.import_csv"))

        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not set(CSV_COLUMNS).issubset(reader.fieldnames):
            flash("CSV needs these columns: " + ", ".join(CSV_COLUMNS), "danger")
            return redirect(url_for("products.import_csv"))

        db = get_db()
        imported = 0
        errors = []
        for row_number, row in enumerate(reader, start=2):
            try:
                values = validate_product(row)
                db.execute(
                    """
                    INSERT INTO products
                        (name, category, unit_price, stock_qty, reorder_level, expiry_date)
                    VALUES
                        (:name, :category, :unit_price, :stock_qty, :reorder_level, :expiry_date)
                    """,
                    values,
                )
                imported += 1
            except (ValueError, TypeError) as error:
                errors.append(f"Row {row_number}: {error}")
        db.commit()
        if imported:
            flash(f"Imported {imported} product(s).", "success")
        if errors:
            flash("Some rows were skipped. " + " ".join(errors[:8]), "warning")
        if not imported and not errors:
            flash("The CSV did not contain any product rows.", "warning")
        return redirect(url_for("products.list_products"))

    return render_template("products/import.html", csv_columns=CSV_COLUMNS)
