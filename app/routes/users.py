from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.db import get_db
from app.routes.auth import roles_required
from app.services.accounts import create_account
from app.utils.security import validate_csrf_token

users_bp = Blueprint("users", __name__, url_prefix="/team")


@users_bp.get("/")
@roles_required("admin")
def index():
    users = get_db().execute(
        """
        SELECT user_id, full_name, username, email, role
        FROM users
        ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, username COLLATE NOCASE
        """
    ).fetchall()
    return render_template("team/index.html", users=users)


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
    db = get_db()
    cursor = db.execute(
        "UPDATE users SET role = 'admin' WHERE user_id = ? AND role = 'cashier'",
        (user_id,),
    )
    db.commit()
    if cursor.rowcount:
        flash("Account promoted to admin.", "success")
    else:
        flash("That cashier account could not be found.", "warning")
    return redirect(url_for("users.index"))
