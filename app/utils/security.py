import secrets

from flask import abort, session


def csrf_token():
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_token(token):
    expected = session.get("_csrf_token")
    if not expected or not token or not secrets.compare_digest(expected, token):
        abort(400)
