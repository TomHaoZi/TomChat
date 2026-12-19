#!/usr/bin/env bash
# localhost.run 反向隧道。域名从 SSH 输出里读出，写入地址文件。
# 这台派上已经验证：不要加 -tt。systemd 没有终端时，-tt 拿不到域名。
set -euo pipefail

OUT="${TOMCHAT_PUBLIC_URL_FILE:-/var/lib/tomchat/public-url.txt}"
HOME_URL="/home/study222/tomchat-public-url.txt"
LOG="${TOMCHAT_LHR_LOG:-/var/lib/tomchat/tomchat-lhr.log}"
mkdir -p "$(dirname "$OUT")"
mkdir -p "$(dirname "$LOG")" 2>/dev/null || true

write_url() {
  local url="$1"
  if printf '%s\n' "$url" > "$OUT" 2>/dev/null; then
    :
  fi
  if [[ -d /home/study222 ]]; then
    printf '%s\n' "$url" > "$HOME_URL" 2>/dev/null || true
  fi
}

# 行缓冲，域名一出来就写进文件。不用伪终端，也不强制分配 TTY。
stdbuf -oL -eL /usr/bin/ssh \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=12 \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -o ExitOnForwardFailure=yes \
  -R 80:127.0.0.1:8765 nokey@localhost.run 2>&1 \
  | stdbuf -oL tr -d '\r' \
  | while IFS= read -r line; do
      printf '%s\n' "$line"
      printf '%s\n' "$line" >> "$LOG" 2>/dev/null || true
      url="$(printf '%s\n' "$line" | grep -oE 'https://[a-zA-Z0-9.-]+\.lhr\.life' | head -n 1 || true)"
      if [[ -n "$url" ]]; then
        write_url "$url"
      fi
    done
