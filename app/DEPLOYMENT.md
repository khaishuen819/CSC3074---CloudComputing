# CampusFind deployment handoff

Use these steps after agreeing on the lab, the database owner and the private
configuration owner. Run commands from the repository root on Linux. This is a
deployment plan. Record actual results separately.

## KS | AMI and launch settings

- Use the team-approved revision containing the AWS integration. During the
  internet-connected build, install Python 3.12, create a virtual environment,
  install `app/requirements.txt` and install the team's production WSGI server.
  Gunicorn is an option and is not included in the current requirements.
- Install the [AWS RDS trust bundle](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html)
  for us-east-1 at `/etc/campusfind/rds-bundle.pem`. Do not bake credentials,
  SQLite files, local reports or Windows virtual environments into the AMI.
- At launch, pass AWS_REGION=us-east-1, CONFIG_BUCKET and CONFIG_KEY to the
  service. Agree on the key, for example config/app-config.json. Set the service
  working directory to the repository root. If using Gunicorn, start it under
  the service manager with `gunicorn --bind 0.0.0.0:5000 'app:create_app()'`
  from the virtual environment. Use the same environment for Flask CLI commands.
- Confirm ALB access to port 5000, health path /health, private connectivity to
  RDS on 3306, S3 access and the two Session Manager endpoints. Use Session
  Manager for administrative access. No SSH rule is needed.

## Database owner | Run once from an authorised host

Use the data stack's DBEndpoint, the actual provisioning user and the VPC
IPv4 CIDR containing the app subnets. Export these non-secret shell variables
as DB_ENDPOINT, DB_ADMIN and VPC_CIDR before previewing. Check the target.

```bash
python app/setup_rds.py --host "$DB_ENDPOINT" --admin "$DB_ADMIN" --create-user-for "$VPC_CIDR"
```

- Preview makes no connection. Append `--apply` only after the owner confirms.
  To create missing tables only, omit `--create-user-for "$VPC_CIDR"` entirely.
  The default database is lostfound on port 3306. Use --ca for a custom CA path.
- Enter secrets only at the hidden terminal prompts. The optional account
  creation uses the agreed lf_app password. If the account already exists,
  review its grants with the owner. Do not drop or reset it to retry.
  MySQL DDL can persist after a later statement fails.
- The script uses schema.sql for missing tables and does not migrate an existing
  schema. Never run the setup as an Auto Scaling boot action.

## Configuration owner | Before starting Flask

Populate the private S3 object using app/app-config.example.json. Set DB_HOST
to the RDS hostname, DB_USER to lf_app, DB_PASSWORD to the matching application
password, S3_BUCKET_NAME to the photo bucket and PRESIGNED_URL_EXPIRY to 300.
Use one shared random 64-character hex FLASK_SECRET_KEY across instances.
Never place the database administrator password in the app configuration.
Verify the EC2 role can read config/*, read and write items/*, and decrypt the
configuration if SSE-KMS is used. Keep passwords and signed URLs out of evidence.

## YJ | Integration checks and Section 4.2 evidence

Run `python -m flask --app app check-db` with the service environment. Capture
the TLS cipher and successful table reads. If the cloud database is new, run
`python -m flask --app app create-admin admin` once. The website admin and
MySQL provisioning user are different accounts.

| Check | Evidence to collect | Observed result |
| --- | --- | --- |
| Open the ALB URL and /health | Timestamp, HTTP status and healthy targets | Pending |
| Post a unique dummy report with a photo | Listing, matching items.photo_key and private S3 object key | Pending |
| Load the photo | Rendered photo, signed request succeeds, unsigned object access denied | Pending |
| Coordinate a target replacement with KS | Before and after target IDs, same report and photo retrieved through the ALB after replacement | Pending |
| Claim the dummy item as admin | Claimed badge, changed dashboard totals, non-null claimed_by after refresh | Pending |

Record actual observations and failures. A health response alone cannot prove
database persistence. Capture evidence before the data stack is removed.
