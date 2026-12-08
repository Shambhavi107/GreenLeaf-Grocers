import base64
from datetime import date, timedelta
from io import BytesIO

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd


def build_report_data(db, start_date, end_date):
    sales_rows = db.execute(
        """
        SELECT s.sale_id, s.sale_date, s.sale_time, s.discount_amount,
               s.total_amount, u.username
        FROM sales AS s
        JOIN users AS u ON u.user_id = s.user_id
        WHERE s.sale_date BETWEEN ? AND ?
        ORDER BY s.sale_date, s.sale_time, s.sale_id
        """,
        (start_date, end_date),
    ).fetchall()
    item_rows = db.execute(
        """
        SELECT s.sale_id, s.sale_date, s.total_amount,
               si.product_id, p.name, p.category, si.quantity, si.price
        FROM sale_items AS si
        JOIN sales AS s ON s.sale_id = si.sale_id
        JOIN products AS p ON p.product_id = si.product_id
        WHERE s.sale_date BETWEEN ? AND ?
        """,
        (start_date, end_date),
    ).fetchall()

    sales = pd.DataFrame([dict(row) for row in sales_rows])
    items = pd.DataFrame([dict(row) for row in item_rows])
    if sales.empty:
        sales = pd.DataFrame(
            columns=["sale_id", "sale_date", "sale_time", "discount_amount", "total_amount", "username"]
        )
    else:
        sales["total_amount"] = pd.to_numeric(sales["total_amount"])
        sales["discount_amount"] = pd.to_numeric(sales["discount_amount"])

    if items.empty:
        items = pd.DataFrame(
            columns=[
                "sale_id", "sale_date", "total_amount", "product_id", "name",
                "category", "quantity", "price", "gross_amount", "net_revenue",
            ]
        )
        daily_quantity = pd.DataFrame(columns=["sale_date", "quantity"])
        products = pd.DataFrame(columns=["name", "category", "quantity", "revenue"])
        categories = pd.DataFrame(columns=["category", "revenue", "share"])
    else:
        items["quantity"] = pd.to_numeric(items["quantity"])
        items["price"] = pd.to_numeric(items["price"])
        items["total_amount"] = pd.to_numeric(items["total_amount"])
        items["gross_amount"] = items["quantity"] * items["price"]
        sale_subtotals = items.groupby("sale_id")["gross_amount"].transform("sum")
        items["net_revenue"] = 0.0
        nonzero_subtotals = sale_subtotals != 0
        items.loc[nonzero_subtotals, "net_revenue"] = (
            items.loc[nonzero_subtotals, "gross_amount"]
            * items.loc[nonzero_subtotals, "total_amount"]
            / sale_subtotals[nonzero_subtotals]
        )
        daily_quantity = (
            items.groupby("sale_date", as_index=False)["quantity"].sum()
            .sort_values("sale_date")
        )
        products = (
            items.groupby(["product_id", "name", "category"], as_index=False)
            .agg(quantity=("quantity", "sum"), revenue=("net_revenue", "sum"))
            .sort_values(["quantity", "revenue"], ascending=[False, False])
            .head(10)
        )
        categories = (
            items.groupby("category", as_index=False)["net_revenue"].sum()
            .rename(columns={"net_revenue": "revenue"})
            .sort_values("revenue", ascending=False)
        )
        total_revenue = float(sales["total_amount"].sum()) if not sales.empty else 0
        categories["share"] = (
            categories["revenue"] / total_revenue * 100 if total_revenue else 0
        )

    daily = (
        sales.groupby("sale_date", as_index=False)
        .agg(revenue=("total_amount", "sum"), bills=("sale_id", "nunique"))
        .sort_values("sale_date")
        if not sales.empty
        else pd.DataFrame(columns=["sale_date", "revenue", "bills"])
    )
    if not sales.empty:
        sales["month"] = pd.to_datetime(sales["sale_date"]).dt.to_period("M").astype(str)
        monthly = (
            sales.groupby("month", as_index=False)
            .agg(revenue=("total_amount", "sum"), bills=("sale_id", "nunique"))
            .sort_values("month")
        )
        total_revenue = float(sales["total_amount"].sum())
        bill_count = int(sales["sale_id"].nunique())
    else:
        monthly = pd.DataFrame(columns=["month", "revenue", "bills"])
        total_revenue = 0.0
        bill_count = 0

    low_stock = db.execute(
        """
        SELECT product_id, name, category, stock_qty, reorder_level
        FROM products
        WHERE is_active = 1 AND stock_qty < reorder_level
        ORDER BY stock_qty, name
        """
    ).fetchall()
    expiring = db.execute(
        """
        SELECT product_id, name, category, stock_qty, expiry_date
        FROM products
        WHERE is_active = 1
          AND expiry_date >= date('now')
          AND expiry_date <= date('now', '+15 days')
        ORDER BY expiry_date, name
        """
    ).fetchall()

    slow_start = (date.fromisoformat(end_date) - timedelta(days=29)).isoformat()
    recent_quantity_rows = db.execute(
        """
        SELECT si.product_id, SUM(si.quantity) AS quantity
        FROM sale_items AS si
        JOIN sales AS s ON s.sale_id = si.sale_id
        WHERE s.sale_date BETWEEN ? AND ?
        GROUP BY si.product_id
        """,
        (slow_start, end_date),
    ).fetchall()
    recent_quantities = {
        row["product_id"]: row["quantity"] for row in recent_quantity_rows
    }
    active_products = db.execute(
        "SELECT product_id, name, category, stock_qty FROM products "
        "WHERE is_active = 1 ORDER BY name"
    ).fetchall()
    active_product_frame = pd.DataFrame([dict(product) for product in active_products])
    if active_product_frame.empty:
        slow_movers = []
    else:
        active_product_frame["_source_order"] = range(len(active_product_frame))
        quantity_by_product = pd.Series(recent_quantities, dtype="int64")
        active_product_frame["quantity_30_days"] = (
            active_product_frame["product_id"]
            .map(quantity_by_product)
            .fillna(0)
            .astype("int64")
        )
        ranked_products = active_product_frame.sort_values(
            ["quantity_30_days", "name", "_source_order"]
        ).head(10)
        slow_movers = ranked_products[
            [
                "product_id",
                "name",
                "category",
                "stock_qty",
                "quantity_30_days",
            ]
        ].to_dict("records")
        for product in slow_movers:
            product["product_id"] = int(product["product_id"])
            product["stock_qty"] = int(product["stock_qty"])
            product["quantity_30_days"] = int(product["quantity_30_days"])

    category_share = (
        float(categories.iloc[0]["share"]) if not categories.empty else 0.0
    )
    return {
        "sales": sales,
        "daily": daily,
        "monthly": monthly,
        "daily_quantity": daily_quantity,
        "products": products,
        "categories": categories,
        "low_stock": low_stock,
        "expiring": expiring,
        "slow_movers": slow_movers,
        "total_revenue": total_revenue,
        "bill_count": bill_count,
        "average_bill": total_revenue / bill_count if bill_count else 0.0,
        "low_stock_count": len(low_stock),
        "top_category_share": category_share,
    }


def create_chart(report, metric):
    if metric == "quantity":
        rows = report["daily_quantity"]
        labels = rows["sale_date"].tolist() if not rows.empty else []
        values = rows["quantity"].tolist() if not rows.empty else []
        title = "Units sold by day"
        ylabel = "Quantity (units)"
        color = "#c9ad72"
    else:
        rows = report["daily"]
        labels = rows["sale_date"].tolist() if not rows.empty else []
        values = rows["revenue"].tolist() if not rows.empty else []
        title = "Revenue by day"
        ylabel = "Revenue (INR)"
        color = "#45c58a"

    figure, axis = plt.subplots(figsize=(9, 3.2), layout="constrained")
    text_color = "#b8c5bb"
    grid_color = "#526057"
    figure.patch.set_alpha(0)
    axis.patch.set_alpha(0)
    if labels:
        axis.bar(labels, values, color=color, width=0.72)
        axis.tick_params(axis="x", labelrotation=35, labelsize=8)
    else:
        axis.text(
            0.5,
            0.5,
            "No sales in this date range",
            ha="center",
            va="center",
            color=text_color,
        )
        axis.set_xticks([])
    axis.set_title(title, loc="left", fontsize=12, fontweight="bold", color="#e5eee7")
    axis.set_ylabel(ylabel, color=text_color)
    axis.tick_params(colors=text_color)
    axis.spines[["top", "right"]].set_visible(False)
    axis.spines[["left", "bottom"]].set_color(grid_color)
    axis.grid(axis="y", color=grid_color, alpha=0.4)
    output = BytesIO()
    figure.savefig(output, format="svg", transparent=True)
    plt.close(figure)
    return base64.b64encode(output.getvalue()).decode("ascii")
