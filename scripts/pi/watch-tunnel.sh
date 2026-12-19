#!/usr/bin/env bash
# 聊天服务停了就拉起来。公网地址失效时，先找日志里的新地址。
# 只有隧道进程不在，或者等过之后仍然没有任何可用地址，才重启穿透。
set -euo pipefail

DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
URL_FILE="${TOMCHAT_PUBLIC_URL_FILE:-$DATA/public-url.txt}"
HOME_URL="/home/study222/tomchat-public-url.txt"
PYTHON="${TOMCHAT_PYTHON:-/opt/tomchat/.venv/bin/python}"
PUBLISH="${TOMCHAT_PUBLISH:-/opt/tomchat/scripts/pi/publish-endpoint.py}"

http_code() {
  curl -sS -o /dev/null -m 12 -w '%{http_code}' "$1" || true
}

service_age() {
  local unit="$1"
  local started now
  started="$(systemctl show -p ActiveEnterTimestampMonotonic --value "$unit" 2>/dev/null || echo 0)"
  now="$(cut -d' ' -f1 /proc/uptime)"
  if [[ -z "$started" || "$started" == "0" ]]; then
    echo 9999
    return
  fi
  awk -v now="$now" -v started="$started" 'BEGIN { printf "%d", now - (started / 1000000) }'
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

live_url() {
  local url
  while IFS= read -r url; do
    [[ -n "$url" ]] || continue
    if [[ "$(http_code "$url")" == "426" ]]; then
      printf '%s' "$url"
      return 0
    fi
  done < <(collect_urls | awk 'NF && !seen[$0]++ { urls[++n]=$0 } END { for (i=n; i>=1; i--) print urls[i] }')
  if [[ "$(http_code http://127.0.0.1:8765/)" == "426" ]] && systemctl is-active --quiet tomchat-lhr.service; then
    url="$(collect_urls | awk 'NF && !seen[$0]++ { urls[++n]=$0 } END { for (i=n; i>=1; i--) print urls[i] }' | head -n 1)"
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
  if [[ -d /home/study222 ]]; then
    printf '%s\n' "$url" > "$HOME_URL" 2>/dev/null || true
  fi
}

publish() {
  local url="$1"
  local state="${TOMCHAT_DATA:-/var/lib/tomchat}/publish-watch.state"
  local last=""
  if [[ -f "$state" ]]; then
    last="$(sed -n '1p' "$state" || true)"
  fi
  # 地址没变时交给 publish 服务按间隔重发，避免监视脚本每 90 秒打一次 ntfy。
  if [[ -z "$url" || "$url" == "$last" ]]; then
    return 0
  fi
  if [[ -x "$PYTHON" && -f "$PUBLISH" ]]; then
    "$PYTHON" "$PUBLISH" >/dev/null || true
  fi
}

wait_local() {
  local _ code
  for _ in $(seq 1 30); do
    code="$(http_code http://127.0.0.1:8765/)"
    if [[ "$code" == "426" ]]; then
      return 0
    fi
    sleep 2
  done
  return 1
}

if ! systemctl is-active --quiet tomchat.service; then
  systemctl restart tomchat.service || true
fi
if ! wait_local; then
  systemctl restart tomchat.service || true
  wait_local || true
fi

if ! systemctl is-active --quiet tomchat-lhr.service; then
  systemctl restart tomchat-lhr.service || true
fi

url=""
if url="$(live_url)"; then
  remember "$url"
  publish "$url"
  exit 0
fi

lhr_age="$(service_age tomchat-lhr.service)"
# 隧道刚起来，或地址刚轮换时，先等新地址出现。不要马上重启。
if [[ "$lhr_age" -lt 120 ]]; then
  for _ in $(seq 1 20); do
    if url="$(live_url)"; then
      remember "$url"
      publish "$url"
      exit 0
    fi
    sleep 3
  done
fi

# 再给正在运行的隧道一点时间。一次检查失败不够重启。
for _ in $(seq 1 6); do
  if url="$(live_url)"; then
    remember "$url"
    publish "$url"
    exit 0
  fi
  sleep 3
done

if systemctl is-active --quiet tomchat-lhr.service && [[ "$lhr_age" -lt 180 ]]; then
  exit 0
fi

systemctl restart tomchat-lhr.service || true
for _ in $(seq 1 25); do
  if url="$(live_url)"; then
    remember "$url"
    publish "$url"
    exit 0
  fi
  sleep 2
done
