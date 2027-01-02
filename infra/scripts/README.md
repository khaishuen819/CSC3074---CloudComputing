# infra/scripts/

Scripts used to prepare EC2 instances.

Owner: Cloud Infrastructure Engineer

## `build-ami.sh`

The app servers have no internet access, so the app and its packages are installed once and saved in a custom AMI. The script installs Python 3.12, the Flask app, Gunicorn, the RDS certificate bundle, the SSM agent and stress-ng, then checks that `/health` returns `OK`.

### Build the AMI
1. Launch a temporary instance **in the default VPC** (it needs internet): Amazon Linux 2023, x86_64, `t3.micro`, 8 GB gp3, instance profile `LabInstanceProfile`, public IP enabled, no inbound rules.
2. Connect with **Session Manager** and run:
   ```bash
   cd /tmp    # Session Manager starts in /usr/bin, where files cannot be saved
   curl -fsSLO https://raw.githubusercontent.com/khaishuen819/CSC3074---CloudComputing/main/infra/scripts/build-ami.sh
   sudo bash build-ami.sh main
   ```
3. Continue only if the last lines show `SUCCESS`.
4. **Actions > Image and templates > Create image**. Name: `lostfound-app-v1`.
5. When the AMI is `available`, **terminate the temporary instance**.

Every app change needs a new AMI (`v2`, `v3`, ...). `/opt/lostfound/REVISION` records which commit is inside.

### Settings given at launch
The AMI holds no passwords or bucket names. The Launch Template user data writes them and then starts the app:

```bash
#!/bin/bash
cat > /etc/lostfound.env <<'ENV'
AWS_REGION=us-east-1
CONFIG_BUCKET=<bucket-name>
CONFIG_KEY=config/app-config.json
ENV
systemctl restart lostfound
```

### Useful commands (Session Manager)
| Purpose | Command |
|---|---|
| App status | `systemctl status lostfound` |
| App log | `sudo journalctl -u lostfound -n 50` |
| Commit in this AMI | `cat /opt/lostfound/REVISION` |
| Load test, 5 minutes | `stress-ng --cpu 0 --timeout 300s` |
