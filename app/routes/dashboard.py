from flask import Blueprint, g, redirect, render_template, url_for

from app.db import get_db
from app.routes.auth import login_required

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
@login_required
def index():
    if g.user["role"] == "cashier":
        return redirect(url_for("billing.new_bill"))

    db = get_db()
    low_stock_count = db.execute(
        "SELECT COUNT(*) AS count FROM products "
        "WHERE is_active = 1 AND stock_qty < reorder_level"
    ).fetchone()["count"]
    expiry_count = db.execute(
        "SELECT COUNT(*) AS count FROM products "
        "WHERE is_active = 1 AND expiry_date >= date('now') "
        "AND expiry_date <= date('now', '+15 days')"
    ).fetchone()["count"]
    recent_sales = db.execute(
        """
        SELECT s.sale_id, s.sale_date, s.sale_time, s.total_amount, u.username
        FROM sales AS s
        JOIN users AS u ON u.user_id = s.user_id
        ORDER BY s.sale_id DESC
        LIMIT 8
        """
    ).fetchall()
    return render_template(
        "dashboard/index.html",
        low_stock_count=low_stock_count,
        expiry_count=expiry_count,
        recent_sales=recent_sales,
    )
