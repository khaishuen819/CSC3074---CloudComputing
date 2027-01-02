"""Public listings and the lost/found reporting form."""

import re
import sqlite3
import pymysql
from datetime import datetime, timedelta
from io import BytesIO
from uuid import uuid4

from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request,
    send_from_directory, url_for,
)
from PIL import Image, ImageOps
from botocore.exceptions import BotoCoreError, ClientError

from .db import get_db
from .forms import ensure_csrf, valid_csrf

bp = Blueprint("reports", __name__)
PHOTO_LIMIT = 5 * 1024 * 1024
TYPES = ("lost", "found")
PAGE_SIZE = 12


@bp.app_template_filter("campus_time")
def campus_time(value):
    # SQLite returns text and PyMySQL returns a datetime. Both use UTC.
    utc = datetime.fromisoformat(value) if isinstance(value, str) else value
    local = utc + timedelta(hours=8)
    return local.strftime("%d %b %Y, %I:%M %p")


@bp.get("/")
def home():
    items = get_db().execute(
        "SELECT * FROM items ORDER BY created_at DESC, id DESC LIMIT 6"
    ).fetchall()
    return render_template("home.html", items=items)


@bp.get("/items")
def browse():
    query = request.args.get("q", "").strip()
    kind = request.args.get("type", "")
    if kind not in TYPES:
        kind = ""
    if len(query) > 150 or "\x00" in query:
        abort(400, "Enter up to 150 characters of search text.")

    filters = []
    params = {}
    if kind:
        filters.append("item_type = :kind")
        params["kind"] = kind
    if query:
        # Treat LIKE wildcards in item names as literal characters.
        term = query.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        params["pattern"] = f"%{term}%"
        filters.append("""(title LIKE :pattern ESCAPE '!'
                        OR description LIKE :pattern ESCAPE '!'
                        OR location LIKE :pattern ESCAPE '!')""")
    where = " WHERE " + " AND ".join(filters) if filters else ""
    db = get_db()
    total = db.execute("SELECT COUNT(*) AS total FROM items" + where, params).fetchone()["total"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(pages, max(1, request.args.get("page", 1, type=int)))
    items = db.execute(
        "SELECT * FROM items" + where +
        " ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset",
        {**params, "limit": PAGE_SIZE, "offset": (page - 1) * PAGE_SIZE},
    ).fetchall()
    return render_template("browse.html", items=items, query=query, kind=kind,
                           total=total, page=page, pages=pages)


def prepare_photo(upload):
    """Validate the image itself and exclude original metadata from the listing."""
    if not upload or not upload.filename:
        raise ValueError("Choose a photo of the item.")
    raw = upload.stream.read(PHOTO_LIMIT + 1)
    if len(raw) > PHOTO_LIMIT:
        raise ValueError("Choose a photo of 5 MB or less.")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 25_000_000:
                raise ValueError("Choose a smaller photo, up to 25 megapixels.")
            image.thumbnail((1600, 1600))
            photo = ImageOps.exif_transpose(image).convert("RGB")
            output = BytesIO()
            photo.save(output, format="JPEG", quality=87)
            return output.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("Choose a valid JPG, PNG or WebP photo.") from error


def save_report(fields, photo):
    db = get_db()
    filename = f"{uuid4().hex}.jpg"
    key = f"items/{filename}"
    local_file = None
    uploaded = False
    try:
        with db:
            db.execute(
                """INSERT INTO items (item_type, title, location, description, photo_key)
                   VALUES (:item_type, :title, :location, :description, :photo_key)""",
                {**fields, "photo_key": key},
            )
            # Commit the listing only after storage succeeds.
            if current_app.config.get("S3_BUCKET_NAME"):
                current_app.extensions["photo_s3"].put_object(
                    Bucket=current_app.config["S3_BUCKET_NAME"], Key=key,
                    Body=photo, ContentType="image/jpeg",
                )
                uploaded = True
            else:
                folder = current_app.config["LOCAL_PHOTOS"]
                folder.mkdir(parents=True, exist_ok=True)
                with (folder / filename).open("xb") as file:
                    local_file = folder / filename
                    file.write(photo)
    except Exception:
        if local_file is not None:
            local_file.unlink(missing_ok=True)
        if uploaded:
            current_app.logger.error("Check S3 object after database commit error: %s", key)
        raise


def show_form(fields, errors=None, status=200):
    ensure_csrf()
    return render_template("report.html", fields=fields, errors=errors or {}), status


@bp.route("/report", methods=["GET", "POST"])
def report():
    if request.method == "GET":
        kind = request.args.get("type")
        return show_form({"item_type": kind if kind in TYPES else ""})

    fields = {k: request.form.get(k, "").strip()
              for k in ("item_type", "title", "location", "description")}
    if not valid_csrf():
        return show_form(fields, {"form": "Your form expired. Choose your photo and try again."}, 400)

    errors = {}
    if fields["item_type"] not in TYPES:
        errors["item_type"] = "Select lost or found."
    for key, label, limit in (("title", "an item name", 150), ("location", "a location", 150),
                              ("description", "a description", 1000)):
        if not fields[key] or len(fields[key]) > limit or "\x00" in fields[key]:
            errors[key] = f"Enter {label} of up to {limit} characters."
    if errors:
        return show_form(fields, errors, 400)
    try:
        photo = prepare_photo(request.files.get("photo"))
    except ValueError as error:
        return show_form(fields, {"photo": str(error)}, 400)
    try:
        save_report(fields, photo)
    except (OSError, sqlite3.Error, pymysql.MySQLError, BotoCoreError, ClientError):
        current_app.logger.exception("Report could not be saved")
        return show_form(fields, {"form": "We couldn't save your report. Please try again."}, 503)
    flash(f"Your report for {fields['title']} is live.")
    return redirect(url_for("reports.home", _anchor="recent"), code=303)


@bp.errorhandler(413)
def oversized_upload(error):
    return show_form({}, {"photo": "Choose a photo of 5 MB or less."}, 413)


def _card_photo_key(s3, bucket, original):
    # Only called after validating the database key. Lambda may still be running.
    preview = original.replace("items/", "thumbnails/", 1)
    try:
        s3.head_object(Bucket=bucket, Key=preview)
    except (ClientError, BotoCoreError):
        # Missing keys can also return 403 when the role cannot list the bucket.
        current_app.logger.debug("Preview unavailable, using original photo")
        return original
    return preview


@bp.get("/items/<int:item_id>/photo")
def item_photo(item_id):
    row = get_db().execute("SELECT photo_key FROM items WHERE id = ?", (item_id,)).fetchone()
    if row is None or not row["photo_key"].startswith("items/"):
        abort(404)
    if current_app.config.get("S3_BUCKET_NAME"):
        key = row["photo_key"]
        if not re.fullmatch(r"items/[0-9a-f]{32}\.jpg", key):
            abort(404)
        s3 = current_app.extensions["photo_s3"]
        bucket = current_app.config["S3_BUCKET_NAME"]
        if current_app.config["USE_THUMBNAILS"] and request.args.get("preview") == "1":
            key = _card_photo_key(s3, bucket, key)
        try:
            url = s3.generate_presigned_url(
                "get_object", Params={"Bucket": bucket, "Key": key},
                ExpiresIn=current_app.config["PRESIGNED_URL_EXPIRY"],
            )
        except (BotoCoreError, ClientError):
            current_app.logger.error("Could not sign photo for report %s", item_id)
            abort(503)
        response = redirect(url)
        response.cache_control.no_store = True
        return response
    return send_from_directory(current_app.config["LOCAL_PHOTOS"], row["photo_key"][6:],
                               mimetype="image/jpeg")
