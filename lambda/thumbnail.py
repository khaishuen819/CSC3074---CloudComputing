"""Create private previews from CampusFind's normalised JPEG uploads."""

import os
import re
from io import BytesIO
from urllib.parse import unquote_plus

import boto3
from PIL import Image


def make_preview(data):
    with Image.open(BytesIO(data), formats=("JPEG",)) as image:
        if max(image.size) > 1600:
            raise ValueError("Expected a CampusFind upload of at most 1600 pixels per side")
        image.thumbnail((480, 480), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.convert("RGB").save(output, "JPEG", quality=82, optimize=True)
        return output.getvalue()


def lambda_handler(event, context):
    bucket = os.environ["S3_BUCKET_NAME"]
    client = None
    created = 0
    for record in event.get("Records", []):
        if (record.get("eventSource") != "aws:s3"
                or not record.get("eventName", "").startswith("ObjectCreated:")):
            continue
        source = record["s3"]
        key = unquote_plus(source["object"]["key"])
        match = re.fullmatch(r"items/([0-9a-f]{32}\.jpg)", key)
        if not match or source["bucket"]["name"] != bucket:
            continue
        if client is None:
            client = boto3.client("s3")
        body = client.get_object(Bucket=bucket, Key=key)["Body"]
        try:
            data = body.read(8 * 1024 * 1024 + 1)
        finally:
            body.close()
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("Oversized upload")
        # Repeated notifications target the same preview, never the original.
        client.put_object(
            Bucket=bucket, Key="thumbnails/" + match.group(1),
            Body=make_preview(data), ContentType="image/jpeg",
        )
        created += 1
    return {"created": created}
