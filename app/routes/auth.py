from functools import wraps

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from app.db import get_db
from app.services.accounts import create_account
from app.services.sessions import (
    AdminSessionLimitReached,
    end_login_session,
    refresh_login_session,
    start_login_session,
)
from app.utils.security import validate_csrf_token

auth_bp = Blueprint("auth", __name__)


@auth_bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        login_session_id = session.get("login_session_id")
        if login_session_id is None:
            session.clear()
            return
        g.user = refresh_login_session(get_db(), login_session_id, user_id)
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
            "SELECT user_id, password_hash FROM users "
            "WHERE username = ? AND is_active = 1",
            (username,),
        ).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("The username or password was not recognized.", "danger")
        else:
            try:
                login_session = start_login_session(get_db(), user["user_id"])
            except AdminSessionLimitReached as error:
                flash(str(error), "danger")
            else:
                if login_session is None:
                    flash(
                        "The username or password was not recognized.",
                        "danger",
                    )
                else:
                    login_session_id = login_session
                    session.clear()
                    session["user_id"] = user["user_id"]
                    session["login_session_id"] = login_session_id
                    return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html")


@auth_bp.route("/register", methods=("GET", "POST"))
def register():
    return _register_account("cashier")


@auth_bp.route("/register/admin", methods=("GET", "POST"))
def register_admin():
    return _register_account("admin")


def _register_account(role):
    if g.user is not None:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        validate_csrf_token(request.form.get("csrf_token"))
        try:
            create_account(get_db(), request.form, role)
        except ValueError as error:
            flash(str(error), "danger")
        else:
            message = (
                "Account created. You can now sign in."
                if role == "cashier"
                else "Admin account created. You can now sign in."
            )
            flash(message, "success")
            return redirect(url_for("auth.login"))

    form_data = {
        field: request.form.get(field, "")
        for field in ("full_name", "username", "email")
    }
    return render_template(
        "auth/register.html",
        form=form_data,
        account_role=role,
    )


@auth_bp.post("/logout")
@login_required
def logout():
    end_login_session(
        get_db(),
        session.get("login_session_id"),
        g.user["user_id"],
    )
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))
