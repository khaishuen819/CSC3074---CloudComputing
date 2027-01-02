import os
import unittest
from io import BytesIO
from unittest.mock import patch

from PIL import Image, UnidentifiedImageError

import thumbnail


NAME = "a" * 32 + ".jpg"


def record(key="items/" + NAME, bucket="photos", action="ObjectCreated:Put"):
    return {"eventSource": "aws:s3", "eventName": action,
            "s3": {"bucket": {"name": bucket}, "object": {"key": key}}}


def jpeg(size):
    stream = BytesIO()
    Image.new("RGB", size, "navy").save(stream, "JPEG")
    stream.seek(0)
    return stream


@patch.dict(os.environ, S3_BUCKET_NAME="photos")
class ThumbnailTests(unittest.TestCase):
    def setUp(self):
        self.s3 = self.enterContext(patch("thumbnail.boto3.client")).return_value

    def test_encoded_key_and_output(self):
        stream = jpeg((1600, 800))
        self.s3.get_object.return_value = {"Body": stream}
        result = thumbnail.lambda_handler({"Records": [record("items%2F" + NAME)]}, None)
        self.assertEqual(result, {"created": 1})
        self.s3.get_object.assert_called_once_with(Bucket="photos", Key="items/" + NAME)
        self.assertTrue(stream.closed)
        args = self.s3.put_object.call_args.kwargs
        self.assertEqual(args["Key"], "thumbnails/" + NAME)
        self.assertEqual(args["ContentType"], "image/jpeg")
        self.assertNotIn("ACL", args)
        with Image.open(BytesIO(args["Body"])) as image:
            self.assertEqual((image.format, image.size), ("JPEG", (480, 240)))

    def test_portrait_and_small_images(self):
        for size, expected in [((600, 900), (320, 480)), ((80, 50), (80, 50))]:
            with Image.open(BytesIO(thumbnail.make_preview(jpeg(size).read()))) as image:
                self.assertEqual(image.size, expected)

    def test_ignore_output_config_other_buckets_and_deletes(self):
        records = [record("thumbnails/" + NAME), record("config/app-config.json"),
                   record("items/../" + NAME), record(bucket="other"),
                   record(action="ObjectRemoved:Delete")]
        self.assertEqual(thumbnail.lambda_handler({"Records": records}, None), {"created": 0})
        self.s3.get_object.assert_not_called()
        self.s3.put_object.assert_not_called()

    def test_repeat_uses_same_destination(self):
        self.s3.get_object.side_effect = [{"Body": jpeg((64, 64))} for _ in range(2)]
        thumbnail.lambda_handler({"Records": [record(), record()]}, None)
        self.assertEqual([c.kwargs["Key"] for c in self.s3.put_object.call_args_list],
                         ["thumbnails/" + NAME] * 2)

    def test_corrupt_upload_does_not_write(self):
        self.s3.get_object.return_value = {"Body": BytesIO(b"invalid")}
        with self.assertRaises(UnidentifiedImageError):
            thumbnail.lambda_handler({"Records": [record()]}, None)
        self.s3.put_object.assert_not_called()

    def test_reject_oversized_dimensions(self):
        with self.assertRaises(ValueError):
            thumbnail.make_preview(jpeg((1601, 100)).read())
