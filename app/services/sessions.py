import secrets
import sqlite3
import time


ADMIN_SESSION_LIMIT = 2
SESSION_IDLE_TIMEOUT_SECONDS = 30 * 60
ADMIN_SESSION_LIMIT_MESSAGE = (
    "Two Admins are already logged in. Try again after an Admin logs out."
)


class AdminSessionLimitReached(ValueError):
    pass


def start_login_session(db, user_id):
    now = int(time.time())
    session_id = secrets.token_urlsafe(32)
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now,))
        user = db.execute(
            "SELECT role FROM users WHERE user_id = ? AND is_active = 1",
            (user_id,),
        ).fetchone()
        if user is None:
            db.rollback()
            return None

        if user["role"] == "admin":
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
            if active_admin_sessions >= ADMIN_SESSION_LIMIT:
                db.commit()
                raise AdminSessionLimitReached(ADMIN_SESSION_LIMIT_MESSAGE)

        db.execute(
            """
            INSERT INTO user_sessions (session_id, user_id, created_at, expires_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                session_id,
                user_id,
                now,
                now + SESSION_IDLE_TIMEOUT_SECONDS,
            ),
        )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
    return session_id


def refresh_login_session(db, session_id, user_id):
    now = int(time.time())
    try:
        cursor = db.execute(
            """
            UPDATE user_sessions
            SET expires_at = ?
            WHERE session_id = ? AND user_id = ? AND expires_at > ?
                AND EXISTS (
                    SELECT 1 FROM users
                    WHERE users.user_id = ? AND users.is_active = 1
                )
            """,
            (
                now + SESSION_IDLE_TIMEOUT_SECONDS,
                session_id,
                user_id,
                now,
                user_id,
            ),
        )
        if cursor.rowcount != 1:
            db.execute(
                "DELETE FROM user_sessions WHERE session_id = ? AND user_id = ?",
                (session_id, user_id),
            )
            db.commit()
            return None

        user = db.execute(
            """
            SELECT user_id, full_name, username, role
            FROM users WHERE user_id = ? AND is_active = 1
            """,
            (user_id,),
        ).fetchone()
        db.commit()
        return user
    except sqlite3.Error:
        db.rollback()
        raise


def end_login_session(db, session_id, user_id):
    if session_id is None:
        return
    try:
        db.execute(
            "DELETE FROM user_sessions WHERE session_id = ? AND user_id = ?",
            (session_id, user_id),
        )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
