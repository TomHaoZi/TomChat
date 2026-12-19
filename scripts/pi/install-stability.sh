#!/usr/bin/env bash
# 让树莓派断电再上电后，聊天、固定地址和公网穿透都能自己恢复。
# 不改 Wi-Fi 密码，不删聊天数据，也不重跑旧环境清理。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/install-stability.sh" >&2
  exit 1
fi

ROOT="${TOMCHAT_ROOT:-/opt/tomchat}"
DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
SRC_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

mkdir -p "$DATA" "$ROOT/scripts/pi"
if [[ "$SRC_DIR" != "$ROOT" ]]; then
  install -m 755 "$SRC_DIR/scripts/pi/lhr-tunnel.sh" "$ROOT/scripts/pi/lhr-tunnel.sh"
  install -m 755 "$SRC_DIR/scripts/pi/watch-tunnel.sh" "$ROOT/scripts/pi/watch-tunnel.sh"
  install -m 755 "$SRC_DIR/scripts/pi/publish-watch.sh" "$ROOT/scripts/pi/publish-watch.sh"
  install -m 755 "$SRC_DIR/scripts/pi/publish-endpoint.py" "$ROOT/scripts/pi/publish-endpoint.py"
fi
chmod 755 "$ROOT/scripts/pi/lhr-tunnel.sh" "$ROOT/scripts/pi/watch-tunnel.sh" "$ROOT/scripts/pi/publish-watch.sh"
install -m 755 "$ROOT/scripts/pi/lhr-tunnel.sh" /usr/local/bin/tomchat-lhr.sh

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "还没有 $ROOT/.venv，先安装 TomChat 服务。" >&2
  exit 1
fi

if [[ ! -f "$DATA/endpoint-sign.key" ]]; then
  "$ROOT/.venv/bin/python" "$ROOT/scripts/pi/publish-endpoint.py" --print-public >/dev/null
fi
chown tomchat:tomchat "$DATA/endpoint-sign.key"
chmod 600 "$DATA/endpoint-sign.key"

# 当前地址如果还在家目录，同步一份到数据目录，监视脚本两边都能读。
if [[ ! -s "$DATA/public-url.txt" && -s /home/study222/tomchat-public-url.txt ]]; then
  grep -oE 'https://[^[:space:]]+' /home/study222/tomchat-public-url.txt | tail -n 1 > "$DATA/public-url.txt" || true
fi
if [[ -f "$DATA/public-url.txt" ]]; then
  chown tomchat:tomchat "$DATA/public-url.txt"
fi

sed \
  -e "s|/opt/tomchat|${ROOT}|g" \
  -e "s|/var/lib/tomchat|${DATA}|g" \
  "$SRC_DIR/scripts/pi/lhr-tunnel.service" > /etc/systemd/system/tomchat-lhr.service
# 这台派原来用 /usr/local/bin/tomchat-lhr.sh，并且把地址写到家目录。两处都更新。
sed -i "s|TOMCHAT_PUBLIC_URL_FILE=/var/lib/tomchat/public-url.txt|TOMCHAT_PUBLIC_URL_FILE=${DATA}/public-url.txt|" /etc/systemd/system/tomchat-lhr.service

install -m 644 "$SRC_DIR/scripts/pi/tomchat-watch.service" /etc/systemd/system/tomchat-watch.service
install -m 644 "$SRC_DIR/scripts/pi/tomchat-watch.timer" /etc/systemd/system/tomchat-watch.timer
sed -e "s|/opt/tomchat|${ROOT}|g" "$SRC_DIR/scripts/pi/tomchat-publish.service" > /etc/systemd/system/tomchat-publish.service
chmod 644 /etc/systemd/system/tomchat-publish.service

mkdir -p /etc/systemd/system/tomchat-lhr.service.d
cat > /etc/systemd/system/tomchat-lhr.service.d/restart.conf << 'EOF'
[Unit]
StartLimitIntervalSec=0

[Service]
Restart=always
RestartSec=3
EOF

systemctl daemon-reload
systemctl enable tomchat.service tomchat-lhr.service tomchat-watch.timer tomchat-publish.service
systemctl restart tomchat.service
systemctl restart tomchat-lhr.service
systemctl enable --now tomchat-publish.service
systemctl enable --now tomchat-watch.timer

bash "$SRC_DIR/scripts/pi/harden.sh"

echo "等待穿透地址…"
for _ in $(seq 1 30); do
  if [[ -s "$DATA/public-url.txt" ]] && "$ROOT/.venv/bin/python" "$ROOT/scripts/pi/publish-endpoint.py"; then
    echo "已发布当前公网地址"
    "$ROOT/.venv/bin/python" "$ROOT/scripts/pi/publish-endpoint.py" --print-public
    exit 0
  fi
  sleep 1
done

echo "服务已启用，但还没有发布公网地址。查看 journalctl -u tomchat-lhr -u tomchat-watch -e" >&2
exit 1
