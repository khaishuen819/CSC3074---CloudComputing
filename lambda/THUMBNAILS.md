# CampusFind photo previews

Run from the repository root with the project Python 3.12 environment.

    python -m unittest discover -s lambda -v

The tests generate JPEG images in memory and mock S3. No AWS credentials are needed.

## Deployment handoff

- Package thumbnail.py and the dependencies from lambda/requirements.txt at the
  ZIP root using Linux wheels matching the chosen Lambda architecture and Python
  runtime. The Windows virtual environment cannot be used as the package.
- Set the handler to thumbnail.lambda_handler and S3_BUCKET_NAME to the photo bucket.
- Coordinate with the bucket owner. Allow S3 to invoke the function from this
  bucket and account. Configure ObjectCreated events filtered to prefix items/
  and suffix .jpg. Preserve existing notifications.
- The execution role needs log access, GetObject on items/* and PutObject on
  thumbnails/* in that bucket. Keep objects private and exclude config/*.
- Upload a new test listing. Verify the original remains and thumbnails/ contains
  a JPEG with the same filename, aspect ratio and longest side at most 480 pixels.
  Existing listings will have no preview until regenerated.

## Enable Flask previews after deployment

The EC2 application role needs s3:GetObject on thumbnails/* in the photo bucket.
Verify access to a generated preview first. Deploy the updated Flask code and
set USE_THUMBNAILS=1 in the application service environment, then restart it.
This is optional and off by default. The existing AMI needs updated code.

Listing cards request ?preview=1. Each request adds one S3 HeadObject check.
If it fails, Flask signs the original instead. Verify the browser receives a
thumbnails/ key for a new listing and an items/ key for an older listing without
a preview. Do not capture signed query strings. Claim pages and local storage
always use originals. To disable, unset USE_THUMBNAILS and restart the service.
