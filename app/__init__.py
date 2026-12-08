import os
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

import click
from flask import Flask, request
from werkzeug.security import generate_password_hash

from app.db import close_db, init_db, get_db
from app.utils.formatting import format_inr
from app.utils.security import csrf_token, validate_csrf_token


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    environment = os.environ.get("GREENLEAF_ENV", "development").strip().lower()
    production = environment == "production"
    secret_key = os.environ.get("FLASK_SECRET_KEY")
    secret_key = secret_key.strip() if secret_key else ""
    if production and len(secret_key) < 32:
        raise RuntimeError(
            "Production requires a stable FLASK_SECRET_KEY of at least 32 characters."
        )

    app.config.from_mapping(
        SECRET_KEY=secret_key or secrets.token_hex(32),
        DEBUG=(
            not production
            and os.environ.get("FLASK_DEBUG", "").strip().lower()
            in {"1", "true", "yes"}
        ),
        DATABASE=os.environ.get(
            "GREENLEAF_DATABASE",
            os.path.join(app.instance_path, "greenleaf.sqlite"),
        ),
    )
    if test_config:
        app.config.update(test_config)
    if production:
        app.config["DEBUG"] = False
        app.config["SESSION_COOKIE_SECURE"] = True
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    from app.routes.auth import auth_bp
    from app.routes.billing import billing_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.products import products_bp
    from app.routes.reports import reports_bp
    from app.routes.users import users_bp

    for blueprint in (
        auth_bp,
        dashboard_bp,
        products_bp,
        billing_bp,
        reports_bp,
        users_bp,
    ):
        app.register_blueprint(blueprint)
    app.teardown_appcontext(close_db)
    app.add_template_filter(format_inr, "inr")
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["now"] = datetime.now

    @app.before_request
    def protect_state_changes():
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            token = request.form.get("csrf_token") or request.headers.get(
                "X-CSRF-Token"
            )
            validate_csrf_token(token)

    @app.cli.command("init-db")
    def init_db_command():
        """Create the application tables."""
        init_db()
        click.echo("Database tables created.")

    @app.cli.command("create-user")
    @click.option("--username", prompt=True)
    @click.option("--role", type=click.Choice(["admin", "cashier"]), prompt=True)
    def create_user_command(username, role):
        """Create an admin or cashier account with a hashed password."""
        username = username.strip()
        if not username:
            raise click.ClickException("Username cannot be empty.")
        if role == "admin" and get_db().execute(
            "SELECT 1 FROM users LIMIT 1"
        ).fetchone():
            raise click.ClickException(
                "Create or promote admin accounts from the admin-only Team access page."
            )
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
        if not password:
            raise click.ClickException("Password cannot be empty.")
        try:
            get_db().execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), role),
            )
            get_db().commit()
        except sqlite3.IntegrityError as error:
            get_db().rollback()
            raise click.ClickException("That username is already in use.") from error
        click.echo(f"Created {role} account '{username}'.")

    return app
