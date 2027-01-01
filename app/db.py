"""Local SQLite setup for development before RDS integration."""

import os
import sqlite3
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext


def local_path():
    if os.environ.get("CONFIG_BUCKET"):
        raise RuntimeError("S3 configuration is enabled. Local SQLite is disabled.")
    return Path(current_app.config["LOCAL_DATABASE"])


def get_db():
    """Reuse a connection for one Flask application context."""
    if "db" not in g:
        path = local_path()
        if not path.is_file():
            raise RuntimeError("Run 'flask --app app init-local-db' first.")
        # Open an existing database only. A typo must not create an empty one.
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        g.db = db
    return g.db


def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@click.command("init-local-db")
@with_appcontext
def init_local_db():
    """Create missing local tables without deleting any listings."""
    path = local_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with current_app.open_resource("schema_local.sql", mode="r", encoding="utf-8") as f:
        schema = f.read()
    db = sqlite3.connect(path)
    try:
        db.executescript(schema)
    finally:
        db.close()
    click.echo(f"Local database ready at {path}")


def init_app(app):
    app.config["LOCAL_DATABASE"] = Path(app.instance_path) / "lostfound.sqlite3"
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_local_db)
