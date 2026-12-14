import re
import sqlite3
import time

from werkzeug.security import generate_password_hash

from app.services.sessions import ADMIN_SESSION_LIMIT


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_account(form):
    full_name = (form.get("full_name") or "").strip()
    username = (form.get("username") or "").strip()
    email = (form.get("email") or "").strip().casefold()
    password = form.get("password") or ""
    confirm_password = form.get("confirm_password") or ""

    if not full_name or not username or not email or not password:
        raise ValueError("Please complete all required fields.")
    if len(full_name) > 120:
        raise ValueError("Full name must be 120 characters or fewer.")
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError(
            "Username must be 3–32 characters using letters, numbers, dots, "
            "underscores, or hyphens."
        )
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        raise ValueError("Enter a valid email address.")
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    if not any(character.isalpha() for character in password) or not any(
        character.isdigit() for character in password
    ):
        raise ValueError("Password must include at least one letter and one number.")
    if password != confirm_password:
        raise ValueError("Passwords do not match.")

    return {
        "full_name": full_name,
        "username": username,
        "email": email,
        "password": password,
    }


def create_account(db, form, role):
    if role not in {"admin", "cashier"}:
        raise ValueError("Choose a valid account role.")
    account = validate_account(form)
    password_hash = generate_password_hash(account["password"])

    try:
        db.execute("BEGIN IMMEDIATE")
        duplicate = db.execute(
            """
            SELECT 1 FROM users
            WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE
            LIMIT 1
            """,
            (account["username"], account["email"]),
        ).fetchone()
        if duplicate is not None:
            raise ValueError("That username or email address is already in use.")

        cursor = db.execute(
            """
            INSERT INTO users (full_name, username, email, password_hash, role)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                account["full_name"],
                account["username"],
                account["email"],
                password_hash,
                role,
            ),
        )
        db.commit()
    except ValueError:
        db.rollback()
        raise
    except sqlite3.IntegrityError as error:
        db.rollback()
        raise ValueError("That username or email address is already in use.") from error
    return cursor.lastrowid


def promote_account_to_admin(db, user_id):
    try:
        db.execute("BEGIN IMMEDIATE")
        cashier = db.execute(
            "SELECT 1 FROM users WHERE user_id = ? AND role = 'cashier' "
            "AND is_active = 1",
            (user_id,),
        ).fetchone()
        if cashier is None:
            db.commit()
            return False

        now = int(time.time())
        active_cashier_sessions = db.execute(
            "SELECT COUNT(*) FROM user_sessions "
            "WHERE user_id = ? AND expires_at > ?",
            (user_id, now),
        ).fetchone()[0]
        active_admin_sessions = db.execute(
            """
            SELECT COUNT(*)
            FROM user_sessions AS login_session
            JOIN users ON users.user_id = login_session.user_id
            WHERE users.role = 'admin' AND users.is_active = 1
                AND login_session.expires_at > ?
            """,
            (now,),
        ).fetchone()[0]
        if active_admin_sessions + active_cashier_sessions > ADMIN_SESSION_LIMIT:
            raise ValueError(
                "Promoting this cashier would exceed the two active "
                "Admin-session limit. Log out an active session before promoting."
            )

        db.execute(
            "UPDATE users SET role = 'admin' WHERE user_id = ? AND role = 'cashier'",
            (user_id,),
        )
        db.commit()
        return True
    except ValueError:
        db.rollback()
        raise
    except sqlite3.IntegrityError as error:
        db.rollback()
        raise


def delete_account(db, user_id, current_user_id):
    if user_id == current_user_id:
        raise ValueError("You cannot delete the account you are currently using.")

    try:
        db.execute("BEGIN IMMEDIATE")
        account = db.execute(
            "SELECT role, is_active FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if account is None:
            db.rollback()
            return None

        if account["role"] == "admin" and account["is_active"]:
            active_admins = db.execute(
                "SELECT COUNT(*) FROM users "
                "WHERE role = 'admin' AND is_active = 1"
            ).fetchone()[0]
            if active_admins <= 1:
                raise ValueError("The last active admin account cannot be deleted.")

        has_sales = db.execute(
            "SELECT 1 FROM sales WHERE user_id = ? LIMIT 1",
            (user_id,),
        ).fetchone() is not None
        db.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))

        if has_sales:
            db.execute(
                "UPDATE users SET is_active = 0 WHERE user_id = ?",
                (user_id,),
            )
        else:
            db.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        db.commit()
        return "deactivated" if has_sales else "deleted"
    except ValueError:
        db.rollback()
        raise
    except sqlite3.IntegrityError as error:
        db.rollback()
        raise ValueError(
            "This account has related records and could not be deleted."
        ) from error
