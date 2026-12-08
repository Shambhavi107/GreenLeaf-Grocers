from functools import wraps

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from app.db import get_db
from app.services.accounts import create_account
from app.utils.security import validate_csrf_token

auth_bp = Blueprint("auth", __name__)


@auth_bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT user_id, full_name, username, role FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if g.user is None:
            session.clear()


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        return view(**kwargs)

    return wrapped_view


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped_view(**kwargs):
            if g.user["role"] not in roles:
                return render_template("errors/403.html"), 403
            return view(**kwargs)

        return wrapped_view

    return decorator


@auth_bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user is not None:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("The username or password was not recognized.", "danger")
        else:
            session.clear()
            session["user_id"] = user["user_id"]
            return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html")


@auth_bp.route("/register", methods=("GET", "POST"))
def register():
    if g.user is not None:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        validate_csrf_token(request.form.get("csrf_token"))
        try:
            create_account(get_db(), request.form, "cashier")
        except ValueError as error:
            flash(str(error), "danger")
        else:
            flash("Account created. You can now sign in.", "success")
            return redirect(url_for("auth.login"))

    form_data = {
        field: request.form.get(field, "")
        for field in ("full_name", "username", "email")
    }
    return render_template("auth/register.html", form=form_data)


@auth_bp.post("/logout")
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
