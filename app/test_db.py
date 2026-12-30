import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from app.db import get_db


class LocalDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONFIG_BUCKET=""))
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "test.sqlite3"
        self.app = self.start_app()

    def start_app(self):
        app = create_app()
        app.config.update(TESTING=True, LOCAL_DATABASE=self.path)
        result = app.test_cli_runner().invoke(args=["init-local-db"])
        self.assertEqual(result.exit_code, 0, result.exception)
        return app

    def post(self, item_type="found", photo_key="items/wallet.jpg"):
        db = get_db()
        with db:
            return db.execute(
                """INSERT INTO items (item_type, title, description, location, photo_key)
                   VALUES (?, ?, ?, ?, ?)""",
                (item_type, "Black wallet", "Owner's initials inside", "Library", photo_key),
            ).lastrowid

    def test_post_survives_restart_and_repeat_setup(self):
        with self.app.app_context():
            item_id = self.post()
        with self.start_app().app_context():
            row = get_db().execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            self.assertEqual(row["title"], "Black wallet")
            self.assertEqual(row["location"], "Library")
            self.assertEqual(row["photo_key"], "items/wallet.jpg")
            self.assertIsNone(row["claimed_by"])
            self.assertIsNotNone(row["created_at"])

    def test_claim_requires_an_existing_user(self):
        with self.app.app_context():
            item_id = self.post("lost")
            db = get_db()
            with self.assertRaises(sqlite3.IntegrityError), db:
                db.execute("UPDATE items SET claimed_by = 999 WHERE id = ?", (item_id,))
            with db:
                admin_id = db.execute(
                    "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, 1)",
                    ("test-admin", "test-only-placeholder"),
                ).lastrowid
                db.execute("UPDATE items SET claimed_by = ? WHERE id = ?", (admin_id, item_id))
            row = db.execute("SELECT claimed_by FROM items WHERE id = ?", (item_id,)).fetchone()
            self.assertEqual(row["claimed_by"], admin_id)

    def test_invalid_listing_data(self):
        with self.app.app_context():
            self.post()
            with self.assertRaises(sqlite3.IntegrityError):
                self.post()  # Duplicate photo key
            with self.assertRaises(sqlite3.IntegrityError):
                self.post("other", "items/other.jpg")
            with self.assertRaises(sqlite3.IntegrityError):
                self.post(photo_key="config/app-config.json")

    def test_local_database_disabled_with_cloud_config(self):
        with patch.dict(os.environ, CONFIG_BUCKET="example"), self.app.app_context():
            with self.assertRaisesRegex(RuntimeError, "SQLite is disabled"):
                get_db()
