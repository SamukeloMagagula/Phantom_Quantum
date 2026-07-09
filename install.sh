#!/usr/bin/env bash
# Quantum Breach Labs v4 - Raspberry Pi installer.
# Run with: sudo bash install.sh
#
# Sets up:
#   - Python venv at /opt/quantum-breach
#   - Static files at /var/www/html
#   - Database at /var/lib/quantum-breach
#   - systemd service "quantum-breach"
#   - Apache reverse proxy on port 80 -> 8000

set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo: sudo bash install.sh"
    exit 1
fi

APP_DIR=/opt/quantum-breach
DATA_DIR=/var/lib/quantum-breach
WEB_DIR=/var/www/html
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Quantum Breach Labs v4 installer ==="
echo

# 1. Packages
echo "[1/6] Installing system packages..."
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip apache2

# 2. Python app + venv
echo "[2/6] Setting up Python app at $APP_DIR..."
mkdir -p "$APP_DIR"
cp "$SRC_DIR/app.py" "$APP_DIR/"
cp "$SRC_DIR/cipher.py" "$APP_DIR/"
cp -r "$SRC_DIR/labs" "$APP_DIR/"

python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet flask werkzeug waitress 'qrcode[pil]'

# 3. Static files at /var/www/html (Apache serves them, but the Flask app
#    will also serve them at /static/. To keep things simple we let Flask
#    serve everything via proxy. We DO still copy them for inspection.)
echo "[3/6] Copying static files..."
mkdir -p "$APP_DIR/static"
cp -r "$SRC_DIR/static/"* "$APP_DIR/static/"

# 4. Data dir
echo "[4/6] Setting up data dir at $DATA_DIR..."
mkdir -p "$DATA_DIR"
chown -R www-data:www-data "$DATA_DIR"

# Patch app.py to put the DB in $DATA_DIR
sed -i "s|DB_PATH = os.path.join(HERE, \"quantum_breach.db\")|DB_PATH = \"$DATA_DIR/quantum_breach.db\"|" "$APP_DIR/app.py"

chown -R www-data:www-data "$APP_DIR"

# 5. systemd service
echo "[5/6] Installing systemd service..."
cat > /etc/systemd/system/quantum-breach.service <<EOF
[Unit]
Description=Quantum Breach Labs v4
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=$APP_DIR
Environment="QB_ADMIN_PASSWORD=QuantumPhysics"
ExecStart=$APP_DIR/venv/bin/python $APP_DIR/app.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable quantum-breach
systemctl restart quantum-breach

# 6. Apache reverse proxy (port 80 -> 8000)
echo "[6/6] Configuring Apache reverse proxy..."
a2enmod proxy proxy_http >/dev/null

cat > /etc/apache2/sites-available/quantum-breach.conf <<'EOF'
<VirtualHost *:80>
    ServerName quantumbreach.local
    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:8000/
    ProxyPassReverse / http://127.0.0.1:8000/
    ErrorLog ${APACHE_LOG_DIR}/qb-error.log
    CustomLog ${APACHE_LOG_DIR}/qb-access.log combined
</VirtualHost>
EOF

a2dissite 000-default >/dev/null 2>&1 || true
a2ensite quantum-breach >/dev/null
systemctl reload apache2

echo
echo "=== INSTALL COMPLETE ==="
echo
echo "  Service:        quantum-breach (systemctl status quantum-breach)"
echo "  Logs:           journalctl -u quantum-breach -f"
echo "  Data:           $DATA_DIR"
echo "  Code:           $APP_DIR"
echo "  Apache proxy:   port 80 -> port 8000"
echo
echo "  TEACHER CODE:   QuantumPhysics"
echo "                  (change this by editing the systemd unit at"
echo "                   /etc/systemd/system/quantum-breach.service)"
echo
IP=$(hostname -I | awk '{print $1}')
echo "  Players go to:  http://$IP"
echo
