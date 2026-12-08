from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from flask import Blueprint, abort, flash, g, redirect, render_template, request, send_file, url_for
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.db import get_db
from app.routes.auth import roles_required
from app.services.billing import create_sale
from app.utils.formatting import to_money

billing_bp = Blueprint("billing", __name__, url_prefix="/billing")


def format_pdf_amount(value):
    return f"INR {to_money(value):,.2f}"


@billing_bp.route("/", methods=("GET", "POST"))
@roles_required("admin", "cashier")
def new_bill():
    db = get_db()
    if request.method == "POST":
        try:
            sale_id = create_sale(
                db,
                g.user["user_id"],
                request.form.getlist("product_id"),
                request.form.getlist("quantity"),
                request.form.get("discount_percent", "0"),
            )
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Bill created and stock updated.", "success")
            return redirect(url_for("billing.receipt", sale_id=sale_id))

    products = db.execute(
        """
        SELECT product_id, name, category, unit_price, stock_qty
        FROM products
        WHERE is_active = 1 AND stock_qty > 0
        ORDER BY category, name
        """
    ).fetchall()
    return render_template("billing/new.html", products=products)


def get_sale(sale_id):
    db = get_db()
    sale = db.execute(
        """
        SELECT s.sale_id, s.sale_date, s.sale_time, s.discount_amount,
               s.total_amount, s.user_id, u.username
        FROM sales AS s
        JOIN users AS u ON u.user_id = s.user_id
        WHERE s.sale_id = ?
        """,
        (sale_id,),
    ).fetchone()
    if sale is None or (
        g.user["role"] == "cashier" and sale["user_id"] != g.user["user_id"]
    ):
        abort(404)
    items = db.execute(
        """
        SELECT p.name, p.category, si.quantity, si.price
        FROM sale_items AS si
        JOIN products AS p ON p.product_id = si.product_id
        WHERE si.sale_id = ?
        ORDER BY p.name
        """,
        (sale_id,),
    ).fetchall()
    subtotal = sum(
        (to_money(item["price"]) * item["quantity"] for item in items),
        Decimal("0.00"),
    )
    return sale, items, subtotal


@billing_bp.get("/<int:sale_id>/receipt")
@roles_required("admin", "cashier")
def receipt(sale_id):
    sale, items, subtotal = get_sale(sale_id)
    return render_template(
        "billing/receipt.html",
        sale=sale,
        items=items,
        subtotal=subtotal,
    )


@billing_bp.get("/<int:sale_id>/pdf")
@roles_required("admin", "cashier")
def download_pdf(sale_id):
    sale, items, subtotal = get_sale(sale_id)
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"GreenLeaf Grocers bill {sale_id}",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("GreenLeaf Grocers", styles["Title"]),
        Paragraph(f"Bill #{sale['sale_id']} &nbsp; | &nbsp; {sale['sale_date']} {sale['sale_time']}", styles["Normal"]),
        Paragraph(f"Served by {escape(sale['username'])}", styles["Normal"]),
        Spacer(1, 8 * mm),
    ]
    rows = [["Product", "Qty", "Unit price (INR)", "Amount (INR)"]]
    for item in items:
        line_total = to_money(item["price"]) * item["quantity"]
        rows.append(
            [
                Paragraph(escape(item["name"]), styles["BodyText"]),
                str(item["quantity"]),
                format_pdf_amount(item["price"]),
                format_pdf_amount(line_total),
            ]
        )
    rows.extend(
        [
            ["", "", "Subtotal", format_pdf_amount(subtotal)],
            ["", "", "Discount", format_pdf_amount(sale["discount_amount"])],
            ["", "", "Total payable", format_pdf_amount(sale["total_amount"])],
        ]
    )
    table = Table(rows, colWidths=[88 * mm, 18 * mm, 38 * mm, 38 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#176b4a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("GRID", (0, 0), (-1, -4), 0.4, colors.HexColor("#dce6de")),
                ("LINEABOVE", (2, -3), (-1, -3), 0.7, colors.HexColor("#aab8ae")),
                ("FONTNAME", (2, -1), (-1, -1), "Helvetica-Bold"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([table, Spacer(1, 8 * mm), Paragraph("Thank you for shopping with us.", styles["Normal"])])
    document.build(story)
    output.seek(0)
    return send_file(
        output,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"greenleaf-bill-{sale_id}.pdf",
    )
