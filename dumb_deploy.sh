#!/bin/bash
# Скрипт деплоя для Ubuntu/Debian сервера

set -e
apt update && apt upgrade -y
apt install -y python3 python3-pip python3-venv git nginx


python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt


tee /etc/systemd/system/spambot.service > /dev/null <<EOF
[Unit]
Description=SpamBot Ping Service
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/spambot_ping
Environment=PATH=/root/spambot_ping/venv/bin
ExecStart=/root/spambot_ping/venv/bin/python run_production.py
Restart=always
RestartSec=3
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF


systemctl daemon-reload
systemctl enable spambot
systemctl start spambot
systemctl restart nginx

systemctl status spambot --no-pager

