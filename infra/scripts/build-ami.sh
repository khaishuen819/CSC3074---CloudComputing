#!/usr/bin/env bash
# ------------------------------------------------------------
# build-ami.sh - prepares an EC2 instance to become our custom AMI
#
# The app servers run in private subnets with no internet access, so they
# cannot download anything at boot. This script installs everything once, on a
# temporary build instance that does have internet. An AMI is then made from it.
#
# Run on Amazon Linux 2023 (x86_64):
#   sudo bash build-ami.sh [branch, tag or commit]     (default: main)
#
# No passwords, keys or bucket names are stored in the AMI. Each new instance
# receives its settings from the Launch Template user data.
# ------------------------------------------------------------
set -euo pipefail

APP_REF="${1:-main}"
REPO_URL="https://github.com/khaishuen819/CSC3074---CloudComputing.git"
GUNICORN_VERSION="27.0.1"

APP_HOME="/opt/lostfound"                        # app code + virtual environment
APP_USER="lostfound"                             # runs the app, cannot log in
ENV_FILE="/etc/lostfound.env"                    # written at launch, not here
CA_FILE="/etc/campusfind/rds-bundle.pem"         # path expected by app/db.py
CA_URL="https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem"

step() { echo; echo "==> $*"; }

if [[ $EUID -ne 0 ]]; then
  echo "Run this script with sudo." >&2
  exit 1
fi
if ! grep -q 'platform:al2023' /etc/os-release; then
  echo "This script is for Amazon Linux 2023." >&2
  exit 1
fi

# ------------------------------------------------------------
step "1/7 Install system packages"
# The SSM agent lets us connect with Session Manager, without port 22.
dnf install -y python3.12 git amazon-ssm-agent
systemctl enable amazon-ssm-agent
# stress-ng creates CPU load for the scale-out test. It must be in the AMI
# because the private servers cannot install it later. "stress" is the fallback.
dnf install -y stress-ng || dnf install -y stress

# ------------------------------------------------------------
step "2/7 Create the app user"
# The app does not run as root, so a bug in it cannot control the whole server.
id "$APP_USER" &>/dev/null || useradd --system --no-create-home --shell /sbin/nologin "$APP_USER"

# ------------------------------------------------------------
step "3/7 Download the app code ($APP_REF)"
SRC="$(mktemp -d)"
trap 'rm -rf "$SRC"' EXIT
git clone --quiet "$REPO_URL" "$SRC"
git -C "$SRC" checkout --quiet "$APP_REF"

if [[ ! -f "$SRC/app/aws_config.py" ]]; then
  echo "'$APP_REF' has no app/aws_config.py, so the app cannot use S3 and RDS." >&2
  echo "Merge app/aws-integration first, or pass that branch name." >&2
  exit 1
fi

rm -rf "$APP_HOME"
mkdir -p "$APP_HOME"
cp -R "$SRC/app" "$APP_HOME/app"
rm -f "$APP_HOME"/app/test_*.py
# Records exactly which commit is inside this AMI.
git -C "$SRC" rev-parse HEAD > "$APP_HOME/REVISION"

# ------------------------------------------------------------
step "4/7 Install the Python packages"
python3.12 -m venv "$APP_HOME/venv"
"$APP_HOME/venv/bin/pip" install --quiet --no-cache-dir -r "$APP_HOME/app/requirements.txt"
# Gunicorn is the production web server. Flask's own server is for development.
"$APP_HOME/venv/bin/pip" install --quiet --no-cache-dir "gunicorn==$GUNICORN_VERSION"
# Root owns the code, so the running app can read it but not change it.
chown -R root:root "$APP_HOME"
chmod -R go-w "$APP_HOME"

# ------------------------------------------------------------
step "5/7 Install the RDS certificate bundle"
# The app uses this to check that it is really talking to our RDS database.
mkdir -p "$(dirname "$CA_FILE")"
curl -fsSL "$CA_URL" -o "$CA_FILE"
grep -q 'BEGIN CERTIFICATE' "$CA_FILE"
chmod 644 "$CA_FILE"

# ------------------------------------------------------------
step "6/7 Create the app service"
# ConditionPathExists: the service does not start until user data has written
# the settings file. User data then restarts the service.
cat > /etc/systemd/system/lostfound.service <<UNIT
[Unit]
Description=Campus Lost and Found Flask app
Wants=network-online.target
After=network-online.target
ConditionPathExists=$ENV_FILE

[Service]
User=$APP_USER
WorkingDirectory=$APP_HOME
EnvironmentFile=$ENV_FILE
ExecStart=$APP_HOME/venv/bin/gunicorn --bind 0.0.0.0:5000 --workers 2 --threads 2 --no-control-socket --access-logfile - "app:create_app()"
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable lostfound

# ------------------------------------------------------------
step "7/7 Test, then clean up"
# Starts the app without AWS settings, only to prove that the code, the packages
# and /health work. S3 and RDS are tested later, on a real instance.
cd "$APP_HOME"
runuser -u "$APP_USER" -- "$APP_HOME/venv/bin/gunicorn" \
  --bind 127.0.0.1:5000 --no-control-socket "app:create_app()" &
TEST_PID=$!
HEALTH=""
for _ in {1..15}; do
  sleep 1
  HEALTH="$(curl -fsS http://127.0.0.1:5000/health 2>/dev/null || true)"
  [[ "$HEALTH" == "OK" ]] && break
done
kill "$TEST_PID" 2>/dev/null || true
wait "$TEST_PID" 2>/dev/null || true
if [[ "$HEALTH" != "OK" ]]; then
  echo "FAILED: /health did not return OK. Do not create the AMI." >&2
  exit 1
fi
echo "Load tool: $(command -v stress-ng || command -v stress)"

# Remove anything that should not be copied to every new server.
rm -f "$ENV_FILE" /root/.bash_history /home/*/.bash_history
rm -f /root/.ssh/authorized_keys /home/*/.ssh/authorized_keys
dnf clean all --quiet

echo
echo "SUCCESS: /health returned OK."
echo "App commit: $(cat "$APP_HOME/REVISION")"
echo "Now create the AMI from this instance, then terminate the instance."
