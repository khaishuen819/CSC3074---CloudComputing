"""Local admin provisioning and authenticated views."""

import sqlite3
from time import time

import click
import pymysql
from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, session, url_for,
)
from flask.cli import with_appcontext
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .forms import ensure_csrf, valid_csrf

bp = Blueprint("admin", __name__, url_prefix="/admin")
SESSION_SECONDS = 3600


@click.command("create-admin")
@click.argument("username")
@with_appcontext
def create_admin(username):
    """Create an administrator in the configured database."""
    username = username.strip()
    if not username or len(username) > 64 or not username.isprintable():
        raise click.ClickException("Choose a username of 1 to 64 printable characters.")
    db = get_db()
    password = click.prompt("Password (15 to 256 characters)", hide_input=True,
                            confirmation_prompt=True)
    if not 15 <= len(password) <= 256 or not password.strip():
        raise click.ClickException("Choose a password of 15 to 256 characters.")
    try:
        with db:
            db.execute("INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
                       (username, generate_password_hash(password)))
    except (sqlite3.IntegrityError, pymysql.IntegrityError) as error:
        raise click.ClickException("Username already in use.") from error
    click.echo(f"Created admin account for {username}.")


@bp.before_app_request
def load_admin():
    # Check the role for HTML pages only. Health checks must stay database-independent.
    if request.blueprint != "admin" and request.endpoint not in {
        "reports.home", "reports.browse", "reports.report",
    }:
        return
    g.admin = None
    if "admin_id" in session:
        if session.get("admin_until", 0) > time():
            g.admin = get_db().execute(
                "SELECT id, username FROM users WHERE id = ? AND is_admin = 1",
                (session["admin_id"],),
            ).fetchone()
        if g.admin is None:
            session.clear()


@bp.before_request
def require_admin():
    if g.admin is None and request.endpoint != "admin.login":
        return redirect(url_for("admin.login"), code=303)


@bp.after_request
def prevent_caching(response):
    response.cache_control.no_store = True
    return response


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.admin is not None:
        return redirect(url_for("admin.dashboard"), code=303)
    ensure_csrf()
    if request.method == "GET":
        return render_template("login.html")
    if not valid_csrf():
        return render_template("login.html", error="Your form expired. Please try again."), 400

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if 0 < len(username) <= 64 and 0 < len(password) <= 256:
        user = get_db().execute(
            "SELECT id, password_hash, is_admin FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user is None:
            # Do comparable password work even when the username is unknown.
            generate_password_hash(password)
        elif check_password_hash(user["password_hash"], password) and user["is_admin"]:
            session.clear()
            session["admin_id"] = user["id"]
            session["admin_until"] = int(time()) + SESSION_SECONDS
            ensure_csrf()
            return redirect(url_for("admin.dashboard"), code=303)

    return render_template("login.html", username=username[:64],
                           error="Invalid username or password."), 401


@bp.get("")
def dashboard():
    counts = get_db().execute(
        "SELECT COUNT(*) AS total, COUNT(claimed_by) AS claimed FROM items"
    ).fetchone()
    return render_template("admin.html", counts=counts)


@bp.route("/items/<int:item_id>/claim", methods=["GET", "POST"])
def claim(item_id):
    if request.method == "POST" and not valid_csrf():
        abort(400, "Your form expired. Reload the report and try again.")

    db = get_db()
    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    if request.method == "GET" and item["claimed_by"] is None:
        return render_template("claim.html", item=item)

    if request.method == "POST":
        # Two admins may have opened the same report. Only the first update wins.
        with db:
            result = db.execute(
                "UPDATE items SET claimed_by = ? WHERE id = ? AND claimed_by IS NULL",
                (g.admin["id"], item_id),
            )
        if result.rowcount == 1:
            flash(f"{item['title']} marked as claimed.", "success")
            return redirect(url_for("admin.dashboard"), code=303)

    flash(f"{item['title']} was already marked as claimed.", "notice")
    return redirect(url_for("admin.dashboard"), code=303)


@bp.post("/logout")
def logout():
    if not valid_csrf():
        abort(400, "Your form expired. Reload the admin page and try again.")
    session.clear()
    return redirect(url_for("reports.home"), code=303)
