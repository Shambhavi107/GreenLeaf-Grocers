import re
import sqlite3

from werkzeug.security import generate_password_hash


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

    try:
        cursor = db.execute(
            """
            INSERT INTO users (full_name, username, email, password_hash, role)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                account["full_name"],
                account["username"],
                account["email"],
                generate_password_hash(account["password"]),
                role,
            ),
        )
        db.commit()
    except sqlite3.IntegrityError as error:
        db.rollback()
        raise ValueError("That username or email address is already in use.") from error
    return cursor.lastrowid
