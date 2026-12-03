# app/

Flask application for the Lost & Found board.

Planned contents:
- Routes: post an item, browse/search items, mark an item as claimed, admin login
- `/health` endpoint for the load balancer health check
- S3 integration for photo uploads (boto3)
- RDS MySQL connection and database schema

The app must be **stateless**: photos go to S3 (never the instance disk), and every instance uses the same `FLASK_SECRET_KEY` from the environment.

Owner: Application Developer
