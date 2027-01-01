import os
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import pymysql

from app import create_app
from app.db import get_db
from app.reports import save_report


class MySQLTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONFIG_BUCKET="", CONFIG_KEY=""))
        self.app = create_app()
        self.app.config.update(TESTING=True, CONFIG_BUCKET="test-only", DB_PORT=3306,
                               DB_HOST="db.example.invalid", DB_USER="lf_app",
                               DB_PASSWORD="test-only", DB_NAME="lostfound",
                               RDS_CA_BUNDLE=__file__, S3_BUCKET_NAME="test-photos")
        self.s3 = self.app.extensions["photo_s3"] = Mock()
        self.connect = self.enterContext(patch("app.db.pymysql.connect"))
        self.conn = self.connect.return_value
        self.cursor = self.conn.cursor.return_value

    def test_tls_reuse_and_close(self):
        with self.app.app_context():
            db = get_db()
            self.assertIs(db, get_db())
            db.execute("SELECT id FROM items WHERE id = ?", (1,))
            self.cursor.execute.assert_called_once_with("SELECT id FROM items WHERE id = %s", (1,))
        self.connect.assert_called_once()
        options = self.connect.call_args.kwargs
        self.assertTrue(options["ssl_verify_identity"])
        self.assertTrue(options["ssl_verify_cert"])
        self.assertEqual(options["ssl_ca"], __file__)
        self.assertFalse(options["autocommit"])
        self.conn.close.assert_called_once()

    def test_missing_ca_fails_without_sqlite(self):
        self.app.config["RDS_CA_BUNDLE"] = __file__ + ".missing"
        client = self.app.test_client()
        with self.assertLogs(self.app.logger, "ERROR"):
            self.assertEqual(client.get("/items").status_code, 503)
        self.assertEqual(client.get("/health").status_code, 200)
        self.connect.assert_not_called()

    def test_search_and_datetime(self):
        self.cursor.fetchone.return_value = {"total": 1}
        self.cursor.fetchall.return_value = [dict(id=1, item_type="lost", title="Pen",
            description="blue", location="Hall", claimed_by=None, created_at=datetime(2026, 1, 1))]
        response = self.app.test_client().get("/items?q=pen&type=lost")
        self.assertIn(b"08:00 AM", response.data)
        sql, params = self.cursor.execute.call_args.args
        self.assertIn("%(pattern)s", sql)
        self.assertIn("LIMIT %(limit)s", sql)
        self.assertEqual(params["pattern"], "%pen%")

    def test_write_transaction(self):
        fields = dict(item_type="found", title="Pen", description="blue", location="Hall")
        with self.app.app_context():
            save_report(fields, b"test")
            self.conn.commit.assert_called_once()
            self.s3.put_object.side_effect = OSError("upload failed")
            with self.assertRaises(OSError):
                save_report(fields, b"test")
            self.conn.rollback.assert_called_once()
            self.conn.commit.assert_called_once()

    def test_check_db(self):
        self.cursor.fetchone.return_value = {"Value": "test-cipher"}
        result = self.app.test_cli_runner().invoke(args=["check-db"])
        self.assertEqual(result.exit_code, 0, result.exception)
        self.assertIn("test-cipher", result.output)
        self.assertEqual(self.cursor.execute.call_count, 3)
        self.conn.commit.assert_not_called()
