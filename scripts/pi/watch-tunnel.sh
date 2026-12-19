#!/usr/bin/env bash
# 聊天服务或穿透断了就拉起来，并把当前公网地址重新签名发布。
# 开机后先等服务和隧道自己起来。旧地址失效时先等新地址，不要马上重启隧道。
set -euo pipefail

DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
URL_FILE="${TOMCHAT_PUBLIC_URL_FILE:-$DATA/public-url.txt}"
HOME_URL="/home/study222/tomchat-public-url.txt"
PYTHON="${TOMCHAT_PYTHON:-/opt/tomchat/.venv/bin/python}"
PUBLISH="${TOMCHAT_PUBLISH:-/opt/tomchat/scripts/pi/publish-endpoint.py}"

http_code() {
  local url="$1"
  curl -sS -o /dev/null -m 12 -w '%{http_code}' "$url" || true
}

read_url() {
  local url=""
  if [[ -f "$URL_FILE" ]]; then
    url="$(grep -oE 'https://[^[:space:]]+' "$URL_FILE" | tail -n 1 || true)"
  fi
  if [[ -z "$url" && -f "$HOME_URL" ]]; then
    url="$(grep -oE 'https://[^[:space:]]+' "$HOME_URL" | tail -n 1 || true)"
  fi
  printf '%s' "$url"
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

wait_public() {
  local url="$1"
  local _ code
  for _ in $(seq 1 8); do
    code="$(http_code "$url")"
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

url="$(read_url)"
lhr_age="$(service_age tomchat-lhr.service)"
# 隧道刚起来时，文件里可能还是上一次的旧地址。先等新地址写进来。
if [[ "$lhr_age" -lt 90 ]]; then
  for _ in $(seq 1 20); do
    url="$(read_url)"
    if [[ -n "$url" ]] && wait_public "$url"; then
      break
    fi
    sleep 2
  done
fi

url="$(read_url)"
need_restart=0
if ! systemctl is-active --quiet tomchat-lhr.service; then
  need_restart=1
elif [[ -z "$url" ]]; then
  if [[ "$lhr_age" -ge 90 ]]; then
    need_restart=1
  fi
elif ! wait_public "$url"; then
  # 连续检查都失败才重启，避免一次超时把还能用的隧道打断。
  need_restart=1
fi

if [[ "$need_restart" -eq 1 ]]; then
  systemctl restart tomchat-lhr.service || true
  for _ in $(seq 1 25); do
    url="$(read_url)"
    if [[ -n "$url" ]] && wait_public "$url"; then
      break
    fi
    sleep 2
  done
fi

url="$(read_url)"
if [[ -n "$url" && "$(http_code "$url")" == "426" && -x "$PYTHON" && -f "$PUBLISH" ]]; then
  if [[ "$url" != "$(tr -d '\n' < "$URL_FILE" 2>/dev/null || true)" ]]; then
    printf '%s\n' "$url" > "$URL_FILE"
  fi
  "$PYTHON" "$PUBLISH" >/dev/null || true
fi
