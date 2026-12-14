import sqlite3
from pathlib import Path

from flask import current_app, g


def get_db():
    if "db" not in g:
        database = current_app.config["DATABASE"]
        if database != ":memory:":
            Path(database).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(database, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    database = g.pop("db", None)
    if database is not None:
        database.close()


def init_db():
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    db = get_db()
    db.executescript(schema)

    user_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()
    }
    if "full_name" not in user_columns:
        db.execute(
            "ALTER TABLE users ADD COLUMN full_name TEXT NOT NULL DEFAULT ''"
        )
    if "email" not in user_columns:
        db.execute("ALTER TABLE users ADD COLUMN email TEXT")
    if "is_active" not in user_columns:
        db.execute(
            "ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL "
            "DEFAULT 1 CHECK (is_active IN (0, 1))"
        )

    db.execute("DROP TRIGGER IF EXISTS limit_admin_accounts_on_insert")
    db.execute("DROP TRIGGER IF EXISTS limit_admin_accounts_on_promotion")

    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase "
        "ON users (username COLLATE NOCASE)"
    )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_nocase "
        "ON users (email COLLATE NOCASE) "
        "WHERE email IS NOT NULL AND email <> ''"
    )
    db.commit()
