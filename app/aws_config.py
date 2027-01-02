"""Read the private application settings once during Flask startup."""

import json
import os
import re
from contextlib import closing

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


def load_config():
    region = os.environ.get("AWS_REGION", "").strip()
    bucket = os.environ.get("CONFIG_BUCKET", "").strip()
    key = os.environ.get("CONFIG_KEY", "").strip()
    if not region or not bucket or not key.startswith("config/") or key.endswith("/"):
        raise RuntimeError("Set AWS_REGION, CONFIG_BUCKET and CONFIG_KEY under config/.")

    try:
        s3 = boto3.client(
            "s3", region_name=region,
            config=Config(signature_version="s3v4", connect_timeout=3, read_timeout=10,
                          retries={"total_max_attempts": 2}),
        )
        response = s3.get_object(Bucket=bucket, Key=key)
        with closing(response["Body"]) as body:
            raw = body.read(65537)
        if len(raw) > 65536:
            raise RuntimeError("S3 configuration exceeds 64 KiB.")
        data = json.loads(raw.decode("utf-8-sig"))
    except (BotoCoreError, ClientError, OSError, ValueError):
        raise RuntimeError("Unable to read the S3 application configuration.") from None

    if not isinstance(data, dict):
        raise RuntimeError("Expected a JSON object for the S3 configuration.")
    # Only transfer known fields. Never pass arbitrary Flask settings from JSON.
    settings = {"AWS_REGION": region, "CONFIG_BUCKET": bucket, "CONFIG_KEY": key}
    for name in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "S3_BUCKET_NAME"):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip() or value.strip().startswith("<"):
            raise RuntimeError(f"Missing or invalid {name} in S3 configuration.")
        settings[name] = value
    for name, maximum in (("DB_PORT", 65535), ("PRESIGNED_URL_EXPIRY", 604800)):
        value = data.get(name)
        if type(value) is not int or not 1 <= value <= maximum:
            raise RuntimeError(f"Missing or invalid {name} in S3 configuration.")
        settings[name] = value
    secret = data.get("FLASK_SECRET_KEY")
    if not isinstance(secret, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", secret):
        raise RuntimeError("Expected a 64-character hexadecimal FLASK_SECRET_KEY.")
    settings["SECRET_KEY"] = secret
    return settings, s3
