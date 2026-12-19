#!/usr/bin/env bash
# 把本机 8765 穿到公网。优先 Cloudflare 快速隧道；被限流时改走 localhost.run。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/install-tunnel.sh" >&2
  exit 1
fi

ROOT="${TOMCHAT_ROOT:-/opt/tomchat}"
DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

install_cloudflared() {
  local arch cf_arch tmp
  arch="$(uname -m)"
  case "$arch" in
    aarch64|arm64) cf_arch="arm64" ;;
    armv7l|armhf) cf_arch="arm" ;;
    x86_64|amd64) cf_arch="amd64" ;;
    *) echo "不支持的架构：$arch" >&2; return 1 ;;
  esac
  if [[ ! -x /usr/local/bin/cloudflared ]]; then
    tmp="$(mktemp)"
    curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${cf_arch}" -o "$tmp"
    install -m 755 "$tmp" /usr/local/bin/cloudflared
    rm -f "$tmp"
  fi
}

write_url_unit() {
  sed \
    -e "s|/opt/tomchat|${ROOT}|g" \
    -e "s|/var/lib/tomchat|${DATA}|g" \
    "$SCRIPT_DIR/cloudflared-url.service" > /etc/systemd/system/tomchat-tunnel-url.service
  chmod 644 /etc/systemd/system/tomchat-tunnel-url.service
  chmod 755 "$ROOT/scripts/pi/write-public-url.sh"
}

start_cloudflare() {
  install_cloudflared
  install -m 644 "$SCRIPT_DIR/cloudflared.service" /etc/systemd/system/tomchat-tunnel.service
  write_url_unit
  systemctl disable --now tomchat-lhr.service >/dev/null 2>&1 || true
  systemctl daemon-reload
  systemctl enable tomchat-tunnel.service tomchat-tunnel-url.service
  systemctl restart tomchat-tunnel.service
  systemctl restart tomchat-tunnel-url.service

  local invocation url
  invocation="$(systemctl show -p InvocationID --value tomchat-tunnel.service)"
  for _ in $(seq 1 20); do
    url="$(journalctl -u tomchat-tunnel.service "_SYSTEMD_INVOCATION_ID=${invocation}" --no-pager -o cat | grep -oE 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' | tail -n 1 || true)"
    if [[ -n "$url" ]]; then
      printf '%s\n' "$url" > "$DATA/public-url.txt"
      chown tomchat:tomchat "$DATA/public-url.txt"
      echo "$url"
      return 0
    fi
    if journalctl -u tomchat-tunnel.service "_SYSTEMD_INVOCATION_ID=${invocation}" --no-pager -o cat | grep -q 'status 429'; then
      return 1
    fi
    sleep 1
  done
  return 1
}

start_lhr() {
  command -v ssh >/dev/null
  chmod 755 "$ROOT/scripts/pi/lhr-tunnel.sh"
  sed \
    -e "s|/opt/tomchat|${ROOT}|g" \
    -e "s|/var/lib/tomchat|${DATA}|g" \
    "$SCRIPT_DIR/lhr-tunnel.service" > /etc/systemd/system/tomchat-lhr.service
  chmod 644 /etc/systemd/system/tomchat-lhr.service
  systemctl disable --now tomchat-tunnel.service tomchat-tunnel-url.service >/dev/null 2>&1 || true
  systemctl daemon-reload
  systemctl enable tomchat-lhr.service
  systemctl restart tomchat-lhr.service

  local invocation url
  invocation="$(systemctl show -p InvocationID --value tomchat-lhr.service)"
  for _ in $(seq 1 30); do
    url="$(journalctl -u tomchat-lhr.service "_SYSTEMD_INVOCATION_ID=${invocation}" --no-pager -o cat | grep -oE 'https://[a-zA-Z0-9.-]+\.lhr\.life' | tail -n 1 || true)"
    if [[ -z "$url" && -f "$DATA/public-url.txt" ]]; then
      url="$(grep -oE 'https://[a-zA-Z0-9.-]+\.lhr\.life' "$DATA/public-url.txt" | tail -n 1 || true)"
    fi
    if [[ -n "$url" ]]; then
      printf '%s\n' "$url" > "$DATA/public-url.txt"
      chown tomchat:tomchat "$DATA/public-url.txt"
      echo "$url"
      return 0
    fi
    sleep 1
  done
  return 1
}

mkdir -p "$DATA"
chown tomchat:tomchat "$DATA"

echo "等待隧道域名…"
if start_cloudflare; then
  echo "客户端填写：把 https 换成 wss，或直接粘贴上面的地址。"
  exit 0
fi

echo "Cloudflare 快速隧道暂时不可用，改用 localhost.run。"
if start_lhr; then
  echo "客户端填写：把 https 换成 wss，或直接粘贴上面的地址。"
  exit 0
fi

echo "隧道已启动，但还没读到域名。查看：journalctl -u tomchat-tunnel.service -u tomchat-lhr.service -e" >&2
exit 1
