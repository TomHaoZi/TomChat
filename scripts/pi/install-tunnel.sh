#!/usr/bin/env bash
# 安装 cloudflared，并把本机 8765 穿到公网。快速隧道域名每次重启可能变化。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/install-tunnel.sh" >&2
  exit 1
fi

ARCH="$(uname -m)"
case "$ARCH" in
  aarch64|arm64) CF_ARCH="arm64" ;;
  armv7l|armhf) CF_ARCH="arm" ;;
  x86_64|amd64) CF_ARCH="amd64" ;;
  *) echo "不支持的架构：$ARCH" >&2; exit 1 ;;
esac

TMP="$(mktemp)"
curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${CF_ARCH}" -o "$TMP"
install -m 755 "$TMP" /usr/local/bin/cloudflared
rm -f "$TMP"

install -m 644 "$(cd "$(dirname "$0")" && pwd)/cloudflared.service" /etc/systemd/system/tomchat-tunnel.service
systemctl daemon-reload
systemctl enable --now tomchat-tunnel.service

echo "等待隧道域名…"
for _ in $(seq 1 30); do
  URL="$(journalctl -u tomchat-tunnel.service -n 80 --no-pager | grep -oE 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' | tail -n 1 || true)"
  if [[ -n "$URL" ]]; then
    echo "$URL" | tee /var/lib/tomchat/public-url.txt
    echo "客户端填写：把 https 换成 wss，或直接粘贴上面的地址并把端口改成 443。"
    exit 0
  fi
  sleep 1
done

echo "隧道已启动，但还没读到域名。查看：journalctl -u tomchat-tunnel.service -e" >&2
exit 1
