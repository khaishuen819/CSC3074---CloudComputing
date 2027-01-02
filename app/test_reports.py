import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError, NoCredentialsError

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

    def use_test_bucket(self):
        self.app.config.update(S3_BUCKET_NAME="test-photos", PRESIGNED_URL_EXPIRY=300)
        client = Mock()
        self.app.extensions["photo_s3"] = client
        return client

    def test_private_s3_photo(self):
        client = self.use_test_bucket()
        self.assertEqual(self.post().status_code, 303)
        with self.app.app_context():
            key = get_db().execute("SELECT photo_key FROM items").fetchone()[0]
        self.assertRegex(key, r"^items/[0-9a-f]{32}\.jpg$")
        put = client.put_object.call_args.kwargs
        self.assertEqual(put["Bucket"], "test-photos")
        self.assertEqual(put["Key"], key)
        self.assertNotIn("ACL", put)
        self.assertEqual(put["ContentType"], "image/jpeg")
        with Image.open(BytesIO(put["Body"])) as image:
            self.assertEqual(image.format, "JPEG")
        self.assertFalse(self.photos.exists())
        client.generate_presigned_url.return_value = "https://example.invalid/photo"
        response = self.client.get("/items/1/photo")
        self.assertEqual(response.location, "https://example.invalid/photo")
        self.assertTrue(response.cache_control.no_store)
        client.generate_presigned_url.assert_called_once_with(
            "get_object", Params={"Bucket": "test-photos", "Key": key}, ExpiresIn=300)

    def test_cards_use_private_preview_only_when_enabled(self):
        s3 = self.use_test_bucket()
        s3.generate_presigned_url.return_value = "https://example.invalid/photo"
        self.assertEqual(self.post().status_code, 303)
        original = s3.put_object.call_args.kwargs["Key"]
        preview = original.replace("items/", "thumbnails/")
        self.app.config["USE_THUMBNAILS"] = False
        self.assertNotIn(b"?preview=1", self.client.get("/items").data)
        self.client.get("/items/1/photo?preview=1")
        s3.head_object.assert_not_called()
        self.app.config["USE_THUMBNAILS"] = True
        self.assertIn(b"/items/1/photo?preview=1", self.client.get("/items").data)
        response = self.client.get("/items/1/photo?preview=1")
        self.assertTrue(response.cache_control.no_store)
        s3.head_object.assert_called_once_with(Bucket="test-photos", Key=preview)
        s3.generate_presigned_url.assert_called_with(
            "get_object", Params={"Bucket": "test-photos", "Key": preview}, ExpiresIn=300)
        self.client.get("/items/1/photo")
        self.assertEqual(s3.head_object.call_count, 1)
        self.assertEqual(s3.generate_presigned_url.call_args.kwargs["Params"]["Key"], original)

    def test_missing_or_inaccessible_preview_uses_original(self):
        s3 = self.use_test_bucket()
        self.app.config["USE_THUMBNAILS"] = True
        s3.generate_presigned_url.return_value = "https://example.invalid/photo"
        self.assertEqual(self.post().status_code, 303)
        original = s3.put_object.call_args.kwargs["Key"]
        for code in ("403", "404", "503"):
            with self.subTest(code=code):
                s3.head_object.side_effect = ClientError({"Error": {"Code": code}}, "HeadObject")
                response = self.client.get("/items/1/photo?preview=1")
                self.assertEqual(response.status_code, 302)
                self.assertEqual(s3.generate_presigned_url.call_args.kwargs["Params"]["Key"], original)

    def test_local_photos_need_no_preview(self):
        self.app.config["USE_THUMBNAILS"] = True
        self.assertEqual(self.post().status_code, 303)
        self.assertNotIn(b"?preview=1", self.client.get("/items").data)
        with self.client.get("/items/1/photo?preview=1") as response:
            self.assertEqual(response.mimetype, "image/jpeg")

    def test_failed_upload_rolls_back_report(self):
        client = self.use_test_bucket()
        client.put_object.side_effect = ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
        with self.assertLogs(self.app.logger, "ERROR"):
            self.assertEqual(self.post().status_code, 503)
        self.check_empty()

    def test_commit_failure_logs_uploaded_key(self):
        client = self.use_test_bucket()
        with self.app.app_context(), get_db() as db:
            db.executescript("""
                CREATE TABLE audit (actor INTEGER REFERENCES users(id) DEFERRABLE INITIALLY DEFERRED);
                CREATE TRIGGER fail_commit AFTER INSERT ON items
                BEGIN INSERT INTO audit VALUES (999); END;
            """)
        with self.assertLogs(self.app.logger, "ERROR") as logs:
            self.assertEqual(self.post().status_code, 503)
        self.assertIn(client.put_object.call_args.kwargs["Key"], logs.output[0])
        client.delete_object.assert_not_called()
        self.check_empty()

    def test_signing_error_and_invalid_key(self):
        client = self.use_test_bucket()
        self.assertEqual(self.post().status_code, 303)
        client.generate_presigned_url.side_effect = NoCredentialsError()
        with self.assertLogs(self.app.logger, "ERROR"):
            self.assertEqual(self.client.get("/items/1/photo").status_code, 503)
        with self.app.app_context(), get_db() as db:
            db.execute("UPDATE items SET photo_key = 'items/../config/private.jpg'")
        self.assertEqual(self.client.get("/items/1/photo").status_code, 404)
        self.assertEqual(client.generate_presigned_url.call_count, 1)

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
