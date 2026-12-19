#!/usr/bin/env bash
# 安装 cloudflared，并把本机 8765 穿到公网。快速隧道域名每次重启可能变化。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/install-tunnel.sh" >&2
  exit 1
fi

ROOT="${TOMCHAT_ROOT:-/opt/tomchat}"
DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

ARCH="$(uname -m)"
case "$ARCH" in
  aarch64|arm64) CF_ARCH="arm64" ;;
  armv7l|armhf) CF_ARCH="arm" ;;
  x86_64|amd64) CF_ARCH="amd64" ;;
  *) echo "不支持的架构：$ARCH" >&2; exit 1 ;;
esac

if [[ ! -x /usr/local/bin/cloudflared ]]; then
  TMP="$(mktemp)"
  curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${CF_ARCH}" -o "$TMP"
  install -m 755 "$TMP" /usr/local/bin/cloudflared
  rm -f "$TMP"
fi

install -m 644 "$SCRIPT_DIR/cloudflared.service" /etc/systemd/system/tomchat-tunnel.service
sed \
  -e "s|/opt/tomchat|${ROOT}|g" \
  -e "s|/var/lib/tomchat|${DATA}|g" \
  "$SCRIPT_DIR/cloudflared-url.service" > /etc/systemd/system/tomchat-tunnel-url.service
chmod 644 /etc/systemd/system/tomchat-tunnel-url.service
chmod 755 "$ROOT/scripts/pi/write-public-url.sh"

mkdir -p "$DATA"
chown tomchat:tomchat "$DATA"
systemctl daemon-reload
systemctl enable tomchat-tunnel.service tomchat-tunnel-url.service
systemctl restart tomchat-tunnel.service
systemctl restart tomchat-tunnel-url.service

echo "等待隧道域名…"
INVOCATION="$(systemctl show -p InvocationID --value tomchat-tunnel.service)"
for _ in $(seq 1 45); do
  URL="$(journalctl -u tomchat-tunnel.service "_SYSTEMD_INVOCATION_ID=${INVOCATION}" --no-pager -o cat | grep -oE 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' | tail -n 1 || true)"
  if [[ -n "$URL" ]]; then
    echo "$URL" | tee "$DATA/public-url.txt"
    chown tomchat:tomchat "$DATA/public-url.txt"
    echo "客户端填写：把 https 换成 wss，或直接粘贴上面的地址并把端口改成 443。"
    exit 0
  fi
  sleep 1
done

echo "隧道已启动，但还没读到域名。查看：journalctl -u tomchat-tunnel.service -e" >&2
exit 1
