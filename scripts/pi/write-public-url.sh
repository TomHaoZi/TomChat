#!/usr/bin/env bash
# 隧道每次拿到新域名时，覆盖写入 public-url.txt。
set -euo pipefail

OUT="${TOMCHAT_PUBLIC_URL_FILE:-/var/lib/tomchat/public-url.txt}"
UNIT="${TOMCHAT_TUNNEL_UNIT:-tomchat-tunnel.service}"
PATTERN='https://[a-zA-Z0-9.-]+\.(trycloudflare\.com|lhr\.life|localhost\.run|serveo\.net)'

mkdir -p "$(dirname "$OUT")"

journalctl -u "$UNIT" -f -n 80 -o cat | while IFS= read -r line; do
  url="$(printf '%s\n' "$line" | grep -oE "$PATTERN" | tail -n 1 || true)"
  if [[ -n "$url" ]]; then
    printf '%s\n' "$url" > "$OUT"
  fi
done
