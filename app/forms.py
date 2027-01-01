"""Session-bound tokens for form submissions."""

import secrets

from flask import request, session


def ensure_csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)


def valid_csrf():
    token = request.form.get("csrf", "")
    return bool(token) and token.isascii() and secrets.compare_digest(token, session.get("csrf", ""))
