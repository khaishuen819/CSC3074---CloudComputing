"""Campus Lost & Found Flask application."""

import os
import secrets
from pathlib import Path

from flask import Flask

from . import admin, db, reports


def create_app():
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
        LOCAL_PHOTOS=Path(app.instance_path) / "items",
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,  # Photo plus multipart form fields.
        SESSION_COOKIE_SAMESITE="Lax",
    )
    db.init_app(app)
    app.cli.add_command(admin.create_admin)
    app.register_blueprint(admin.bp)
    app.register_blueprint(reports.bp)

    @app.get("/health")
    def health():
        # The load balancer checks this instance. A shared RDS or S3 outage
        # should not cause every healthy web server to be replaced.
        return app.response_class("OK", status=200, mimetype="text/plain")

    return app
