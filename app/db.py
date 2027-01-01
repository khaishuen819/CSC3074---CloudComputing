"""Request-scoped SQLite for local development or MySQL for AWS."""

import os
import re
import sqlite3
from pathlib import Path

import click
import pymysql
from flask import current_app, g
from flask.cli import with_appcontext


class MySQLSession:
    """Use a buffered dictionary cursor and explicit write transactions."""

    def __init__(self, config):
        ca = Path(config["RDS_CA_BUNDLE"])
        if not ca.is_file():
            raise pymysql.OperationalError("RDS CA bundle missing. Check RDS_CA_BUNDLE.")
        self.connection = pymysql.connect(
            host=config["DB_HOST"], port=config["DB_PORT"], database=config["DB_NAME"],
            user=config["DB_USER"], password=config["DB_PASSWORD"],
            charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5, read_timeout=10, write_timeout=10,
            ssl_ca=str(ca), ssl_verify_cert=True, ssl_verify_identity=True,
            init_command="SET time_zone = '+00:00'", autocommit=False,
        )
        self.cursor = self.connection.cursor()

    def execute(self, sql, params=None):
        # Translate only placeholders in our fixed SQL templates, never user input.
        if isinstance(params, dict):
            sql = re.sub(r":([a-zA-Z_]\w*)", r"%(\1)s", sql)
        elif params is not None:
            sql = sql.replace("?", "%s")
        self.cursor.execute(sql, params)
        return self.cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is not None:
            self.connection.rollback()
        else:
            self.connection.commit()

    def close(self):
        try:
            self.cursor.close()
        finally:
            self.connection.close()


def local_path():
    if current_app.config.get("CONFIG_BUCKET") or os.environ.get("CONFIG_BUCKET"):
        raise RuntimeError("S3 configuration is enabled. Local SQLite is disabled.")
    return Path(current_app.config["LOCAL_DATABASE"])


def get_db():
    """Reuse a connection for one Flask application context."""
    if "db" not in g:
        if current_app.config.get("CONFIG_BUCKET"):
            g.db = MySQLSession(current_app.config)
            return g.db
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


@click.command("check-db")
@with_appcontext
def check_db():
    """Verify the cloud connection and read access to both tables."""
    if not current_app.config.get("CONFIG_BUCKET"):
        raise click.ClickException("Cloud mode is required for the RDS check.")
    db = get_db()
    tls = db.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'").fetchone()
    if not tls or not tls["Value"]:
        raise click.ClickException("No TLS cipher reported by MySQL.")
    db.execute("SELECT id, username, password_hash, is_admin FROM users LIMIT 0")
    db.execute("SELECT id, item_type, title, location, description, photo_key, "
               "created_at, claimed_by FROM items LIMIT 0")
    click.echo(f"RDS tables readable. TLS cipher {tls['Value']}.")


def database_error(error):
    current_app.logger.error("Database request failed (%s)", type(error).__name__)
    return "Database unavailable. Please try again later.", 503


def init_app(app):
    app.config["RDS_CA_BUNDLE"] = os.environ.get("RDS_CA_BUNDLE", "/etc/campusfind/rds-bundle.pem")
    app.register_error_handler(pymysql.MySQLError, database_error)
    app.cli.add_command(check_db)
    app.config["LOCAL_DATABASE"] = Path(app.instance_path) / "lostfound.sqlite3"
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_local_db)
