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

Leave both `CONFIG_BUCKET` and `CONFIG_KEY` unset for local testing. Cloud mode disables SQLite to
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

## AWS configuration

For cloud startup set `AWS_REGION`, `CONFIG_BUCKET` and `CONFIG_KEY` (for example
`config/app-config.json`). Use the EC2 role to read the private object. Fill the
fields from `app-config.example.json` only in the private configuration. Never
commit actual credentials. The Flask secret must be 64 random hexadecimal
characters shared across instances. Restart the app to reload the settings.

Startup fails if the object is inaccessible or invalid. Leave both configuration
variables unset for local work and tests.

## S3 photos

Cloud uploads send the validated JPEG to a private object under items/.
The database stores only the key. Photo requests redirect to a signed GET
URL for the configured lifetime (300 seconds in the example). The application
requires PutObject and GetObject for photos. An upload failure rolls back the
listing. If a database commit fails after upload, reconcile the logged key
against the database before manual cleanup. The app has no delete permission.

## RDS setup and checks

1. During AMI preparation, install the [AWS RDS CA bundle](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html)
   for the deployment region at `/etc/campusfind/rds-bundle.pem` or set
   `RDS_CA_BUNDLE` to its path. Use the RDS endpoint hostname for DB_HOST.
2. From an authorised host in the VPC, use a database administrator to run
   `app/schema.sql` against the lostfound database. Provision `lf_app` separately
   with TLS required. It needs SELECT and INSERT on users and items, plus
   UPDATE on items.claimed_by. Store only the application credentials in the
   private configuration. Do not use the master account in Flask.
3. With cloud settings enabled on EC2 run `python -m flask --app app check-db`
   to verify TLS and read access without changing records. The health endpoint
   alone does not check RDS. Run `python -m flask --app app create-admin admin`
   once for the new database. Local records and photos are not migrated.
4. Post a sample report, check the S3 object and MySQL row, then confirm the
   photo and claim status persist across app instances. Record actual results.

The app must be **stateless**. Photos go to S3 and all instances share the
same `FLASK_SECRET_KEY` from the private S3 configuration file. On EC2,
`AWS_REGION`, `CONFIG_BUCKET` and `CONFIG_KEY` will locate that file.
Keep the real configuration out of Git.

Owner: Application Developer
