import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash

from app import create_app
from app.db import get_db


class AdminTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONFIG_BUCKET=""))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = create_app()
        self.app.config.update(TESTING=True, LOCAL_DATABASE=root / "test.sqlite3")
        self.runner = self.app.test_cli_runner()
        result = self.runner.invoke(args=["init-local-db"])
        self.assertEqual(result.exit_code, 0, result.exception)
        self.client = self.app.test_client()
        self.password = secrets.token_urlsafe(20)

    def create_admin(self):
        result = self.runner.invoke(args=["create-admin", "staff"],
                                    input=f"{self.password}\n{self.password}\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn(self.password, result.output)

    def token(self):
        with self.client.session_transaction() as session:
            return session["csrf"]

    def login(self, **changes):
        self.assertEqual(self.client.get("/admin/login").status_code, 200)
        data = dict(username="staff", password=self.password, csrf=self.token())
        return self.client.post("/admin/login", data={**data, **changes})

    def add_report(self):
        with self.app.app_context(), get_db() as db:
            db.execute("""INSERT INTO items (id, item_type, title, description, location, photo_key)
                          VALUES (1, 'found', 'Blue pen', 'Metal cap', 'Library', 'items/pen.jpg')""")

    def claimed_by(self):
        with self.app.app_context():
            return get_db().execute("SELECT claimed_by FROM items WHERE id = 1").fetchone()[0]

    def test_confirm_claim_updates_counts_and_public_cards(self):
        self.add_report()
        self.create_admin()
        self.login()
        path = "/admin/items/1/claim"
        for page in ("/", "/items"):
            self.assertIn(b'Mark as claimed', self.client.get(page).data)
        confirmation = self.client.get(path)
        self.assertIn(b"Blue pen", confirmation.data)
        self.assertIn(b"Confirm return", confirmation.data)
        self.assertIsNone(self.claimed_by())
        with self.client.session_transaction() as session:
            admin_id = session["admin_id"]
        response = self.client.post(path, data={"csrf": self.token(), "claimed_by": "999"})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/admin")
        self.assertEqual(self.claimed_by(), admin_id)
        dashboard = self.client.get("/admin").data
        self.assertIn(b"Blue pen", dashboard)
        self.assertIn(b"<dt>Open</dt><dd>0</dd>", dashboard)
        self.assertIn(b"<dt>Claimed</dt><dd>1</dd>", dashboard)
        visitor = self.app.test_client()
        for page in ("/", "/items?q=pen"):
            self.assertIn(b">Claimed</span>", visitor.get(page).data)
            self.assertNotIn(b"Mark as claimed", self.client.get(page).data)

    def test_claim_requires_admin_and_valid_token(self):
        self.add_report()
        path = "/admin/items/1/claim"
        self.assertNotIn(b"Mark as claimed", self.client.get("/items").data)
        self.assertEqual(self.client.get(path).location, "/admin/login")
        self.assertEqual(self.client.post(path).location, "/admin/login")
        self.create_admin()
        self.login()
        self.assertEqual(self.client.post(path, data={"csrf": "wrong"}).status_code, 400)
        self.assertEqual(self.client.post("/admin/items/42/claim",
                                         data={"csrf": self.token()}).status_code, 404)
        with self.app.app_context(), get_db() as db:
            db.execute("UPDATE users SET is_admin = 0")
        self.assertEqual(self.client.post(path, data={"csrf": self.token()}).location, "/admin/login")
        self.assertIsNone(self.claimed_by())

    def test_stale_confirmation_cannot_replace_first_admin(self):
        self.add_report()
        self.create_admin()
        self.login()
        path = "/admin/items/1/claim"
        self.assertEqual(self.client.get(path).status_code, 200)
        # Simulate another admin completing the return while this form is open.
        with self.app.app_context(), get_db() as db:
            db.execute("""INSERT INTO users (id, username, password_hash, is_admin)
                          VALUES (2, 'another', 'unused', 1)""")
            db.execute("UPDATE items SET claimed_by = 2 WHERE id = 1")
        response = self.client.post(path, data={"csrf": self.token()}, follow_redirects=True)
        self.assertIn(b"already marked as claimed", response.data)
        self.assertEqual(self.claimed_by(), 2)

    def test_cli_hashes_password_and_rejects_duplicate(self):
        self.create_admin()
        other = secrets.token_urlsafe(20)
        result = self.runner.invoke(args=["create-admin", "STAFF"], input=f"{other}\n{other}\n")
        self.assertNotEqual(result.exit_code, 0)
        with self.app.app_context():
            rows = get_db().execute("SELECT * FROM users").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["is_admin"], 1)
            self.assertTrue(check_password_hash(rows[0]["password_hash"], self.password))

    def test_login_access_and_logout(self):
        self.create_admin()
        self.assertEqual(self.client.get("/admin").location, "/admin/login")
        self.client.get("/admin/login")
        old_token = self.token()
        response = self.login()
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, "/admin")
        page = self.client.get("/admin")
        self.assertIn(b"staff", page.data)
        self.assertTrue(page.cache_control.no_store)
        self.assertNotEqual(old_token, self.token())
        self.assertEqual(self.client.get("/admin/logout").status_code, 405)
        self.assertEqual(self.client.post("/admin/logout", data={"csrf": old_token}).status_code, 400)
        self.assertEqual(self.client.get("/admin").status_code, 200)
        response = self.client.post("/admin/logout", data={"csrf": self.token()})
        self.assertEqual(response.location, "/")
        self.assertEqual(self.client.get("/admin").location, "/admin/login")

    def test_session_expiry_and_public_navigation(self):
        self.create_admin()
        self.assertIn(b'href="/admin/login"', self.client.get("/").data)
        self.assertEqual(self.login().status_code, 303)
        self.assertIn(b'Admin dashboard', self.client.get("/items").data)
        with self.client.session_transaction() as session:
            expiry = session["admin_until"]
        with patch("app.admin.time", return_value=expiry):
            self.assertIn(b'Admin login', self.client.get("/items").data)
            self.assertEqual(self.client.get("/admin").location, "/admin/login")

    def test_invalid_login_and_revoked_role(self):
        self.create_admin()
        self.assertEqual(self.login(csrf="").status_code, 400)
        for change in (dict(password="wrong"), dict(username="missing")):
            response = self.login(**change)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn(self.password.encode(), response.data)
            self.assertEqual(self.client.get("/admin").location, "/admin/login")
        self.assertEqual(self.login().status_code, 303)
        with self.app.app_context():
            with get_db() as db:
                db.execute("UPDATE users SET is_admin = 0")
        self.assertEqual(self.client.get("/admin").location, "/admin/login")
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.client.get("/admin").location, "/admin/login")
