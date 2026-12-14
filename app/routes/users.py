from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.db import get_db
from app.routes.auth import roles_required
from app.services.accounts import (
    create_account,
    delete_account,
    promote_account_to_admin,
)
from app.utils.security import validate_csrf_token

users_bp = Blueprint("users", __name__, url_prefix="/team")


@users_bp.get("/")
@roles_required("admin")
def index():
    db = get_db()
    users = db.execute(
        """
        SELECT user_id, full_name, username, email, role, is_active
        FROM users
        ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, username COLLATE NOCASE
        """
    ).fetchall()
    return render_template(
        "team/index.html",
        users=users,
    )


@users_bp.post("/create")
@roles_required("admin")
def create():
    validate_csrf_token(request.form.get("csrf_token"))
    role = request.form.get("role", "")
    try:
        create_account(get_db(), request.form, role)
    except ValueError as error:
        flash(str(error), "danger")
    else:
        flash(f"{role.title()} account created.", "success")
    return redirect(url_for("users.index"))


@users_bp.post("/<int:user_id>/promote")
@roles_required("admin")
def promote(user_id):
    validate_csrf_token(request.form.get("csrf_token"))
    try:
        promoted = promote_account_to_admin(get_db(), user_id)
    except ValueError as error:
        flash(str(error), "danger")
    else:
        if promoted:
            flash("Account promoted to admin.", "success")
        else:
            flash("That cashier account could not be found.", "warning")
    return redirect(url_for("users.index"))


@users_bp.post("/<int:user_id>/delete")
@roles_required("admin")
def delete(user_id):
    validate_csrf_token(request.form.get("csrf_token"))
    try:
        result = delete_account(get_db(), user_id, g.user["user_id"])
    except ValueError as error:
        flash(str(error), "danger")
    else:
        if result == "deactivated":
            flash(
                "Account deactivated. Historical sales and reports are preserved.",
                "success",
            )
        elif result == "deleted":
            flash("Account deleted.", "success")
        else:
            flash("That account could not be found.", "warning")
    return redirect(url_for("users.index"))
