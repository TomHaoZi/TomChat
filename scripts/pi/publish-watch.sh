#!/usr/bin/env bash
# 只负责把当前还能打开的公网地址签名发布出去。不重启隧道。
set -euo pipefail

DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
URL_FILE="${TOMCHAT_PUBLIC_URL_FILE:-$DATA/public-url.txt}"
HOME_URL="/home/study222/tomchat-public-url.txt"
PYTHON="${TOMCHAT_PYTHON:-/opt/tomchat/.venv/bin/python}"
PUBLISH="${TOMCHAT_PUBLISH:-/opt/tomchat/scripts/pi/publish-endpoint.py}"
STATE="$DATA/publish-watch.state"
REPUBLISH_SECONDS="${TOMCHAT_REPUBLISH_SECONDS:-900}"

http_code() {
  curl -sS -o /dev/null -m 12 -w '%{http_code}' "$1" || true
}

collect_urls() {
  local file url
  for file in "$URL_FILE" "$HOME_URL" "$DATA/public-url.txt"; do
    [[ -f "$file" ]] || continue
    url="$(grep -oE 'https://[a-zA-Z0-9.-]+\.lhr\.life' "$file" | tail -n 1 || true)"
    [[ -n "$url" ]] && printf '%s\n' "$url"
  done
  journalctl -u tomchat-lhr.service -n 80 --no-pager -o cat 2>/dev/null \
    | grep -oE 'https://[a-zA-Z0-9.-]+\.lhr\.life' || true
}

newest_url() {
  collect_urls | awk 'NF && !seen[$0]++ { urls[++n]=$0 } END { for (i=n; i>=1; i--) print urls[i] }' | head -n 1
}

live_url() {
  local url seen=""
  while IFS= read -r url; do
    [[ -n "$url" ]] || continue
    case " $seen " in
      *" $url "*) continue ;;
    esac
    seen="$seen $url"
    if [[ "$(http_code "$url")" == "426" ]]; then
      printf '%s' "$url"
      return 0
    fi
  done < <(collect_urls | awk 'NF && !seen[$0]++ { urls[++n]=$0 } END { for (i=n; i>=1; i--) print urls[i] }')
  # 派上访问自己的公网域名可能失败。本机服务和隧道都在时，仍发布最新地址。
  if [[ "$(http_code http://127.0.0.1:8765/)" == "426" ]] && systemctl is-active --quiet tomchat-lhr.service; then
    url="$(newest_url)"
    if [[ -n "$url" ]]; then
      printf '%s' "$url"
      return 0
    fi
  fi
  return 1
}

remember() {
  local url="$1"
  mkdir -p "$DATA"
  printf '%s\n' "$url" > "$URL_FILE"
  chown tomchat:tomchat "$URL_FILE" 2>/dev/null || true
}

publish_if_needed() {
  local url="$1"
  local now last_url last_ts
  now="$(date +%s)"
  last_url=""
  last_ts=0
  if [[ -f "$STATE" ]]; then
    last_url="$(sed -n '1p' "$STATE" || true)"
    last_ts="$(sed -n '2p' "$STATE" || true)"
  fi
  [[ "$last_ts" =~ ^[0-9]+$ ]] || last_ts=0
  if [[ "$url" == "$last_url" && $((now - last_ts)) -lt "$REPUBLISH_SECONDS" ]]; then
    return 0
  fi
  if [[ -x "$PYTHON" && -f "$PUBLISH" ]]; then
    if "$PYTHON" "$PUBLISH" >/dev/null; then
      printf '%s\n%s\n' "$url" "$now" > "$STATE"
      chown tomchat:tomchat "$STATE" 2>/dev/null || true
      return 0
    fi
    return 1
  fi
  return 1
}

while true; do
  wait_seconds=5
  if url="$(live_url)"; then
    remember "$url"
    if ! publish_if_needed "$url"; then
      # ntfy 限流时不要每 5 秒重发，否则下载客户端会一直看到旧地址。
      wait_seconds=60
    fi
  fi
  sleep "$wait_seconds"
done
