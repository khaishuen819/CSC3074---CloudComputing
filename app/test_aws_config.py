import json
import os
import secrets
import unittest
from io import BytesIO
from unittest.mock import ANY, patch

from botocore.exceptions import ClientError

from app import create_app
from app.db import local_path


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, AWS_REGION="us-east-1",
                                     CONFIG_BUCKET="test-bucket", CONFIG_KEY="config/app-config.json"))
        self.client = self.enterContext(patch("app.aws_config.boto3.client"))
        self.get = self.client.return_value.get_object
        self.data = dict(DB_HOST="db.example.invalid", DB_PORT=3306, DB_NAME="lostfound",
                         DB_USER="lf_app", DB_PASSWORD=secrets.token_hex(12),
                         S3_BUCKET_NAME="photos", FLASK_SECRET_KEY=secrets.token_hex(32),
                         PRESIGNED_URL_EXPIRY=300, DEBUG=True)

    def test_local_skips_aws(self):
        with patch.dict(os.environ, CONFIG_BUCKET="", CONFIG_KEY=""):
            self.assertEqual(create_app().test_client().get("/health").status_code, 200)
        self.client.assert_not_called()

    def test_load_once_and_disable_local_storage(self):
        stream = BytesIO(json.dumps(self.data).encode())
        self.get.return_value = {"Body": stream}
        app = create_app()
        self.assertTrue(stream.closed)
        self.assertFalse(app.debug)
        self.assertEqual(app.secret_key, self.data["FLASK_SECRET_KEY"])
        self.assertEqual(app.config["PRESIGNED_URL_EXPIRY"], 300)
        self.assertEqual(app.config["DB_USER"], "lf_app")
        self.assertEqual(app.test_client().get("/health").data, b"OK")
        self.client.assert_called_once_with("s3", region_name="us-east-1", config=ANY)
        self.assertEqual(self.client.call_args.kwargs["config"].signature_version, "s3v4")
        self.assertIs(app.extensions["photo_s3"], self.client.return_value)
        self.get.assert_called_once_with(Bucket="test-bucket", Key="config/app-config.json")
        with app.app_context(), patch.dict(os.environ, CONFIG_BUCKET=""):
            with self.assertRaisesRegex(RuntimeError, "SQLite is disabled"):
                local_path()

    def test_partial_setup_rejected(self):
        with patch.dict(os.environ, CONFIG_KEY=""):
            with self.assertRaises(RuntimeError):
                create_app()
        self.client.assert_not_called()

    def test_invalid_config(self):
        for changes in ({"DB_PORT": True}, {"PRESIGNED_URL_EXPIRY": 0},
                        {"DB_HOST": "<rds-endpoint>"}, {"FLASK_SECRET_KEY": "short"}):
            self.get.return_value = {"Body": BytesIO(json.dumps(self.data | changes).encode())}
            with self.assertRaises(RuntimeError):
                create_app()
        self.get.return_value = {"Body": BytesIO(b"invalid json")}
        with self.assertRaises(RuntimeError):
            create_app()

    def test_access_denied_stops_startup(self):
        self.get.side_effect = ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")
        with self.assertRaisesRegex(RuntimeError, "Unable to read"):
            create_app()
