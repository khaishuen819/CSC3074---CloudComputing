import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import create_app
from app.db import get_db
from app.reports import PHOTO_LIMIT


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CONFIG_BUCKET=""))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.photos = root / "items"
        self.app = create_app()
        self.app.config.update(TESTING=True, LOCAL_DATABASE=root / "test.sqlite3",
                               LOCAL_PHOTOS=self.photos)
        result = self.app.test_cli_runner().invoke(args=["init-local-db"])
        self.assertEqual(result.exit_code, 0, result.exception)
        self.client = self.app.test_client()
        self.assertEqual(self.client.get("/report").status_code, 200)
        with self.client.session_transaction() as session:
            self.token = session["csrf"]

    def post(self, **changes):
        photo = BytesIO()
        Image.new("RGB", (50, 30), "green").save(photo, format="PNG")
        photo.seek(0)
        data = dict(csrf=self.token, item_type="lost", title="Keys", location="Library",
                    description="Silver key ring", photo=(photo, "../../unsafe.png"))
        response = self.client.post("/report", data={**data, **changes})
        # Werkzeug may spool a large multipart test request to a temporary file.
        self.addCleanup(response.request.input_stream.close)
        return response

    def check_empty(self):
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM items").fetchone()[0], 0)
        self.assertEqual(list(self.photos.glob("*")), [])

    def test_lost_and_found_with_photos(self):
        for kind in ("lost", "found"):
            response = self.post(item_type=kind, title="Keys & <tag>")
            self.assertEqual(response.status_code, 303)
            page = self.client.get(response.location)
            self.assertIn(b"Keys &amp; &lt;tag&gt;", page.data)
            self.assertIn(b"is live.", page.data)
        with self.app.app_context():
            rows = get_db().execute("SELECT * FROM items ORDER BY id").fetchall()
        self.assertEqual([r["item_type"] for r in rows], ["lost", "found"])
        for row in rows:
            self.assertRegex(row["photo_key"], r"^items/[0-9a-f]{32}\.jpg$")
            with self.client.get(f"/items/{row['id']}/photo") as photo:
                self.assertEqual(photo.mimetype, "image/jpeg")
                with Image.open(BytesIO(photo.data)) as image:
                    self.assertEqual(image.format, "JPEG")
                    image.load()
        self.assertEqual(self.client.get("/items/999/photo").status_code, 404)

    def test_browse_and_filter_reports(self):
        self.assertIn(b'href="/items"', self.client.get("/").data)
        self.assertIn(b"No reports yet", self.client.get("/items").data)
        self.post(title="Black Wallet", description="Leather case")
        self.post(title="Apple Pencil", item_type="found")
        page = self.client.get("/items").data
        self.assertLess(page.index(b"Apple Pencil"), page.index(b"Black Wallet"))
        for query in ("q=+WALLET+", "q=leather", "type=lost"):
            results = self.client.get("/items?" + query).data
            self.assertIn(b"Black Wallet", results)
            self.assertNotIn(b"Apple Pencil", results)
        found = self.client.get("/items?q=library&type=found").data
        self.assertIn(b"Apple Pencil", found)
        self.assertNotIn(b"Black Wallet", found)
        self.assertIn(b"No matching reports", self.client.get("/items?q=wallet&type=found").data)

    def test_search_uses_literal_text(self):
        self.post(title="100%_cotton")
        self.post(title="100A cotton")
        results = self.client.get("/items", query_string={"q": "%_"}).data
        self.assertIn(b"100%_cotton", results)
        self.assertNotIn(b"100A cotton", results)
        results = self.client.get("/items", query_string={"q": '<tag>"'}).data
        self.assertNotIn(b"<tag>", results)
        self.assertIn(b"&lt;tag&gt;", results)

    def test_browse_pages_keep_search_and_type(self):
        for i in range(13):
            self.post(title=f"Book {i:02}")
        self.post(title="Book found", item_type="found")
        home = self.client.get("/").data
        self.assertEqual(home.count(b"<article>"), 6)
        self.assertNotIn(b"<h3>Book 00</h3>", home)
        first = self.client.get("/items?q=Book&type=lost").data
        self.assertEqual(first.count(b"<article>"), 12)
        self.assertNotIn(b"Book 00", first)
        self.assertIn(b"q=Book&amp;type=lost&amp;page=2", first)
        second = self.client.get("/items?q=Book&type=lost&page=2").data
        self.assertEqual(second.count(b"<article>"), 1)
        self.assertIn(b"Book 00", second)
        self.assertIn(b"Previous", second)
        self.assertNotIn(b"Next", second)

    def test_rejects_invalid_fields_and_images(self):
        invalid = [
            {"csrf": "wrong"}, {"title": "  "}, {"location": " "}, {"item_type": "sold"},
            {"description": "a" * 1001}, {"photo": (BytesIO(b""), "")},
            {"photo": (BytesIO(b"fake image"), "fake.jpg")},
            {"photo": (BytesIO(b"x" * (PHOTO_LIMIT + 1)), "big.png")},
        ]
        for change in invalid:
            with self.subTest(field=next(iter(change))):
                with self.post(**change) as response:
                    self.assertEqual(response.status_code, 400)
                self.check_empty()

    def test_request_limit(self):
        self.app.config["MAX_CONTENT_LENGTH"] = 100
        self.assertEqual(self.post().status_code, 413)
        self.check_empty()

    def test_database_failure_cleans_up_photo(self):
        with self.app.app_context():
            get_db().execute("""CREATE TRIGGER fail_insert BEFORE INSERT ON items
                                BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertLogs(self.app.logger, "ERROR"):
            self.assertEqual(self.post().status_code, 503)
        self.check_empty()
