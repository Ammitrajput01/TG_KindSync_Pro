#!/usr/bin/env bash
# ==============================================================================
# 🚀 TG KINDSYNC PRO - 1-CLICK LINUX VPS DEPLOYMENT & SYSTEMD SETUP
# ==============================================================================

set -e

echo "============================================================"
echo "  🚀 TG KINDSYNC PRO CLOUD PRODUCTION INSTALLER"
echo "  - Kind Doctor & Team Enterprise Suite"
echo "============================================================"
echo ""

# Ensure we execute in project root directory
cd "$(dirname "$0")/.."
CURRENT_DIR=$(pwd)
CURRENT_USER=$(whoami)

# 1. Update system packages & Apply High-Throughput TCP BBR Tuning
echo "[+] Step 1/5: Installing System Dependencies & Build Tools..."
sudo apt-get update -y
sudo apt-get install -y python3 python3-pip python3-venv build-essential libffi-dev libssl-dev git curl aria2 libjemalloc2 zram-config iptables-persistent netfilter-persistent 2>/dev/null || sudo apt-get install -y python3 python3-pip python3-venv build-essential libffi-dev libssl-dev git curl aria2

# Scale Linux TCP Socket Buffers, Backpressure (tcp_notsent_lowat) & Enable Google BBR
sudo sysctl -w net.core.default_qdisc=fq 2>/dev/null || true
sudo sysctl -w net.core.rmem_max=16777216 2>/dev/null || true
sudo sysctl -w net.core.wmem_max=16777216 2>/dev/null || true
sudo sysctl -w net.ipv4.tcp_rmem="4096 87380 16777216" 2>/dev/null || true
sudo sysctl -w net.ipv4.tcp_wmem="4096 65536 16777216" 2>/dev/null || true
sudo sysctl -w net.ipv4.tcp_congestion_control=bbr 2>/dev/null || true
sudo sysctl -w net.ipv4.tcp_notsent_lowat=16384 2>/dev/null || true
sudo sysctl -w net.core.somaxconn=10240 2>/dev/null || true
sudo sysctl -w vm.swappiness=60 2>/dev/null || true

# 2. Setup Python Virtual Environment
echo "[+] Step 2/5: Setting up Python Virtual Environment..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# 3. Create Persistent Directories
mkdir -p logs db_backups

# 4. Open Port 8080 for Web Dashboard (Oracle Cloud Firewall)
echo "[+] Step 3/5: Opening Port 8080 in Oracle Cloud / Ubuntu Firewall..."
if command -v iptables &> /dev/null; then
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8080 -j ACCEPT 2>/dev/null || sudo iptables -A INPUT -p tcp --dport 8080 -j ACCEPT
    if command -v netfilter-persistent &> /dev/null; then
        sudo netfilter-persistent save 2>/dev/null || true
    fi
fi

# 5. Create Systemd Background Services (Auto-Restart on Reboot)
echo "[+] Step 4/5: Creating Systemd Services for 24/7 Autopilot..."

sudo bash -c "cat <<EOF > /etc/systemd/system/tg-forwarder.service
[Unit]
Description=TG KindSync Pro Forwarder Engine
After=network.target
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
Type=simple
User=${CURRENT_USER}
WorkingDirectory=${CURRENT_DIR}
Environment=\"PYTHONPATH=${CURRENT_DIR}\" \"PYTHONUNBUFFERED=1\" \"AUTO_START_LIVE=1\" \"MALLOC_ARENA_MAX=2\" \"PYTHONMALLOC=malloc\"
ExecStart=${CURRENT_DIR}/.venv/bin/python -O ${CURRENT_DIR}/main.py --live
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
LimitNOFILE=65535
LimitNPROC=65535
MemoryHigh=2.0G
MemoryMax=2.5G
StandardOutput=append:${CURRENT_DIR}/logs/forwarder_service.log
StandardError=append:${CURRENT_DIR}/logs/forwarder_service.log

[Install]
WantedBy=multi-user.target
EOF"

sudo bash -c "cat <<EOF > /etc/systemd/system/tg-kinddoc-bot.service
[Unit]
Description=Kind Doctor Telegram Operator Bot (@KindDoc_bot)
After=network.target
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
Type=simple
User=${CURRENT_USER}
WorkingDirectory=${CURRENT_DIR}
Environment=\"PYTHONPATH=${CURRENT_DIR}\" \"PYTHONUNBUFFERED=1\" \"MALLOC_ARENA_MAX=2\" \"PYTHONMALLOC=malloc\"
ExecStart=${CURRENT_DIR}/.venv/bin/python -O -m devi.operator.telegram_bot
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
LimitNOFILE=65535
LimitNPROC=65535
MemoryHigh=1.0G
MemoryMax=1.5G
StandardOutput=append:${CURRENT_DIR}/logs/bot_service.log
StandardError=append:${CURRENT_DIR}/logs/bot_service.log

[Install]
WantedBy=multi-user.target
EOF"

sudo bash -c "cat <<EOF > /etc/systemd/system/tg-dashboard.service
[Unit]
Description=DEVI Web Dashboard (Port 8080)
After=network.target
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
Type=simple
User=${CURRENT_USER}
WorkingDirectory=${CURRENT_DIR}
Environment=\"PYTHONPATH=${CURRENT_DIR}\" \"PYTHONUNBUFFERED=1\" \"MALLOC_ARENA_MAX=2\" \"PYTHONMALLOC=malloc\"
ExecStart=${CURRENT_DIR}/.venv/bin/python -O ${CURRENT_DIR}/web_dashboard.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
LimitNOFILE=65535
LimitNPROC=65535
MemoryHigh=800M
MemoryMax=1.2G
StandardOutput=append:${CURRENT_DIR}/logs/dashboard_service.log
StandardError=append:${CURRENT_DIR}/logs/dashboard_service.log

[Install]
WantedBy=multi-user.target
EOF"

sudo bash -c "cat <<EOF > /etc/systemd/system/tg-sentinel.service
[Unit]
Description=DEVI Sentinel AI Observer & Daily Briefings
After=network.target tg-dashboard.service
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
Type=simple
User=${CURRENT_USER}
WorkingDirectory=${CURRENT_DIR}
Environment=\"PYTHONPATH=${CURRENT_DIR}\" \"PYTHONUNBUFFERED=1\" \"SENTINEL_DISABLE_WEB=1\" \"MALLOC_ARENA_MAX=2\" \"PYTHONMALLOC=malloc\"
ExecStart=${CURRENT_DIR}/.venv/bin/python -O ${CURRENT_DIR}/sentinel_observer.py --daemon --no-web
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
LimitNOFILE=65535
LimitNPROC=65535
MemoryHigh=700M
MemoryMax=1.0G
StandardOutput=append:${CURRENT_DIR}/logs/sentinel_service.log
StandardError=append:${CURRENT_DIR}/logs/sentinel_service.log

[Install]
WantedBy=multi-user.target
EOF"
sudo systemctl daemon-reload
chmod +x deploy/update_oracle.sh
echo "[+] Step 4/5: Systemd Services Installed Successfully (with --live Headless Autopilot)!"
echo ""
echo "============================================================"
echo "  🎉 DEPLOYMENT COMPLETE!"
echo "============================================================"
echo ""
echo "  To start all services in the background:"
echo "    sudo systemctl start tg-forwarder tg-kinddoc-bot tg-dashboard"
echo ""
echo "  To enable auto-start on VPS boot:"
echo "    sudo systemctl enable tg-forwarder tg-kinddoc-bot tg-dashboard"
echo ""
echo "  To check live status:"
echo "    sudo systemctl status tg-forwarder"
echo "    sudo systemctl status tg-kinddoc-bot"
echo "    sudo systemctl status tg-dashboard"
echo ""
echo "  To update code anytime with 1-click:"
echo "    ./deploy/update_oracle.sh"
echo "============================================================"
