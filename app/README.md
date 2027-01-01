# app/

Flask application for the Lost & Found board.

## Local setup and health check

Run these PowerShell commands from the repository root. For a fresh checkout,
create the virtual environment with `py -3.12 -m venv .venv` first.

```powershell
.\.venv\Scripts\python.exe -m pip install -r app/requirements.txt
.\.venv\Scripts\python.exe -m flask --app app init-local-db
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m flask --app app run --port 5000
```

Open <http://127.0.0.1:5000/> and choose **I lost an item** or **I found an item**.
Enter a name, campus location and description, then attach a JPG, PNG or WebP
photo up to 5 MB and 25 megapixels. The homepage shows the six latest reports.

For the health check, open <http://127.0.0.1:5000/health>. Expect HTTP 200 and the text `OK`.
Use Ctrl+C to stop the local server. The health check runs without AWS
credentials or MySQL. It tests only whether the Flask process can respond.

## Local database

The setup command creates `users` and `items` in `instance/lostfound.sqlite3`.
Running it again preserves existing data. Git ignores the instance folder.
Tests use temporary databases, so they leave your development records untouched.

Use `app/schema_local.sql` for SQLite and `app/schema.sql` for RDS MySQL.
Keep the columns in sync when changing the schema. The local setup creates
missing tables only. It does not alter existing tables.

Leave `CONFIG_BUCKET` unset for local testing. Setting it disables SQLite to
prevent a deployed instance from saving listings to its own disk. The RDS
connection and S3 photo uploads are still pending.

## Local photos

For development, Flask validates and re-encodes uploads as JPEG files under
`instance/items/`. Each listing stores the generated key, such as `items/<uuid>.jpg`.
Use sample photos without personal information. The form uses a temporary
session key for local development, so refresh open forms after a server restart.

## Browse and search

Choose **Browse all items** beside Recent reports or open `/items`.
Search by a phrase in the item name, description or location. Choose Lost
or Found to narrow the results. Clear filters restores the full list.
Reports appear newest first, 12 per page. The URL keeps the search and
report type when you move between pages, e.g. `/items?q=library&type=found`.

## Local admin login

After setting up SQLite, create an account once from the repository root.
Replace `admin` with a different username if needed.

```powershell
.\.venv\Scripts\python.exe -m flask --app app create-admin admin
```

Enter a password of 15 to 256 characters twice at the hidden prompts.
The database stores a salted password hash. There is no default account.
The command rejects duplicate usernames and does not reset passwords.

Start Flask and choose **Admin login** in the footer or open
<http://127.0.0.1:5000/admin/login>. The dashboard shows the counts of open
and claimed reports. Use **Sign out** when finished. Admin sessions last
one hour at most. A restart with a new local secret key ends existing sessions.
Posting and browsing remain public.

## Record a return

Sign in as an admin, choose **Browse all items**, then **Mark as claimed**
on an open report. Check the photo and details before choosing **Confirm return**.
Cancel leaves the report unchanged. The dashboard shows the updated counts.
The report stays visible to everyone with a **Claimed** badge.

The database records the confirming admin's ID in `items.claimed_by`. Only the
first confirmation changes the record. There is no undo action in the app.

## Planned application features
- S3 integration for photo uploads (boto3)
- RDS MySQL connection and database schema

The app must be **stateless**. Photos go to S3 and all instances share the
same `FLASK_SECRET_KEY` from the private S3 configuration file. On EC2,
`AWS_REGION`, `CONFIG_BUCKET` and `CONFIG_KEY` will locate that file.
Keep the real configuration out of Git.

Owner: Application Developer
