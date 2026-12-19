#!/usr/bin/env bash
# localhost.run 反向隧道。域名从 SSH 横幅里读出，写入 public-url.txt。
set -euo pipefail

OUT="${TOMCHAT_PUBLIC_URL_FILE:-/var/lib/tomchat/public-url.txt}"
mkdir -p "$(dirname "$OUT")"

# -tt 让远端打出可抓取的域名横幅；-N 不执行远程命令。
ssh -tt \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=12 \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -o ExitOnForwardFailure=yes \
  -N -R 80:127.0.0.1:8765 nokey@localhost.run 2>&1 | while IFS= read -r line; do
  printf '%s\n' "$line"
  url="$(printf '%s\n' "$line" | grep -oE 'https://[a-zA-Z0-9.-]+\.lhr\.life' | tail -n 1 || true)"
  if [[ -n "$url" ]]; then
    printf '%s\n' "$url" > "$OUT"
    if [[ -d /home/study222 && -w /home/study222 ]]; then
      printf '%s\n' "$url" > /home/study222/tomchat-public-url.txt || true
    fi
    if [[ -x /opt/tomchat/.venv/bin/python && -f /opt/tomchat/scripts/pi/publish-endpoint.py ]]; then
      /opt/tomchat/.venv/bin/python /opt/tomchat/scripts/pi/publish-endpoint.py >/dev/null || true
    fi
  fi
done
