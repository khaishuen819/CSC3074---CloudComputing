"""One-time provisioning by the database owner. Never run at app startup."""

import argparse
from getpass import getpass
from ipaddress import IPv4Network
from pathlib import Path

import pymysql
from pymysql.constants import CLIENT


def provision(db, network, password):
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with db.cursor() as cursor:
        # Only the trusted, versioned schema file uses multi-statement execution.
        cursor.execute(schema)
        while cursor.nextset():
            pass
        if password is None:
            return
        # A duplicate account stops the operation before any grants are issued.
        cursor.execute("CREATE USER 'lf_app'@%s IDENTIFIED BY %s REQUIRE SSL",
                       (network, password))
        cursor.execute("GRANT SELECT, INSERT ON lostfound.users TO 'lf_app'@%s",
                       (network,))
        cursor.execute("GRANT SELECT, INSERT, UPDATE (claimed_by) "
                       "ON lostfound.items TO 'lf_app'@%s", (network,))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="RDS endpoint hostname")
    parser.add_argument("--admin", required=True, help="MySQL provisioning user")
    parser.add_argument("--ca", default="/etc/campusfind/rds-bundle.pem")
    parser.add_argument("--create-user-for", type=IPv4Network, metavar="VPC_CIDR",
                        help="Also create lf_app for this private IPv4 network")
    parser.add_argument("--apply", action="store_true", help="Execute the setup")
    args = parser.parse_args()
    network = args.create_user_for
    if network and not any(network.subnet_of(IPv4Network(block))
                           for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        parser.error("Choose the private VPC network that contains the app instances.")
    print(f"Target {args.host}:3306/lostfound. Create missing users and items tables.")
    if network:
        print(f"Also create TLS-only lf_app for {network} and grant table permissions.")
    if not args.apply:
        print("Preview only. No connection made.")
        return
    if not Path(args.ca).is_file():
        parser.error("Missing RDS CA bundle.")
    password = None
    if network:
        password = getpass("New lf_app password: ")
        if not password.strip() or password != getpass("Repeat lf_app password: "):
            parser.error("Application passwords are empty or do not match.")
    try:
        with pymysql.connect(host=args.host, database="lostfound", user=args.admin,
                             password=getpass("MySQL administrator password: "),
                             charset="utf8mb4", connect_timeout=5, autocommit=True,
                             ssl_ca=args.ca, ssl_verify_cert=True, ssl_verify_identity=True,
                             client_flag=CLIENT.MULTI_STATEMENTS) as db:
            provision(db, str(network), password)
    except (pymysql.MySQLError, OSError) as exc:
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else "unknown"
        raise SystemExit(f"Setup failed ({code}). Check tables and grants before retrying. "
                         "Earlier statements may have succeeded.") from None
    print("Setup statements completed. Verify from the application host with check-db.")


if __name__ == "__main__":
    main()
