import csv
from io import StringIO

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from app.db import get_db
from app.routes.auth import roles_required
from app.services.reports import build_report_data, create_chart
from app.utils.dates import report_date_range

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def get_report_period():
    return report_date_range(
        request.args.get("start", ""),
        request.args.get("end", ""),
    )


@reports_bp.get("/")
@roles_required("admin")
def index():
    try:
        start_date, end_date = get_report_period()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("reports.index"))

    metric = request.args.get("metric", "revenue")
    if metric not in {"revenue", "quantity"}:
        metric = "revenue"
    report = build_report_data(get_db(), start_date, end_date)
    chart = create_chart(report, metric)
    return render_template(
        "reports/index.html",
        report=report,
        chart=chart,
        metric=metric,
        start_date=start_date,
        end_date=end_date,
    )


@reports_bp.get("/export.csv")
@roles_required("admin")
def export_csv():
    try:
        start_date, end_date = get_report_period()
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("reports.index"))

    report = build_report_data(get_db(), start_date, end_date)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "sale_id", "sale_date", "sale_time", "cashier", "bill_total_inr",
            "discount_inr",
        ]
    )
    for sale in report["sales"].itertuples(index=False):
        writer.writerow(
            [
                sale.sale_id,
                sale.sale_date,
                sale.sale_time,
                sale.username,
                f"{sale.total_amount:.2f}",
                f"{sale.discount_amount:.2f}",
            ]
        )

    filename = f"greenleaf-sales-{start_date}-to-{end_date}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
