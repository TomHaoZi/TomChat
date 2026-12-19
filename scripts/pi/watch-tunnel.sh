#!/usr/bin/env bash
# 聊天服务或穿透断了就拉起来，并把当前公网地址重新签名发布。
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

if ! systemctl is-active --quiet tomchat.service; then
  systemctl restart tomchat.service || true
fi

local_code="$(http_code http://127.0.0.1:8765/)"
if [[ "$local_code" != "426" ]]; then
  systemctl restart tomchat.service || true
  sleep 2
fi

url=""
if [[ -f "$URL_FILE" ]]; then
  url="$(grep -oE 'https://[^[:space:]]+' "$URL_FILE" | tail -n 1 || true)"
elif [[ -f "$HOME_URL" ]]; then
  url="$(grep -oE 'https://[^[:space:]]+' "$HOME_URL" | tail -n 1 || true)"
fi

need_restart=0
if ! systemctl is-active --quiet tomchat-lhr.service; then
  need_restart=1
elif [[ -z "$url" ]]; then
  need_restart=1
else
  public_code="$(http_code "$url")"
  if [[ "$public_code" != "426" ]]; then
    need_restart=1
  fi
fi

if [[ "$need_restart" -eq 1 ]]; then
  systemctl restart tomchat-lhr.service || true
  for _ in $(seq 1 20); do
    if [[ -f "$URL_FILE" ]]; then
      url="$(grep -oE 'https://[^[:space:]]+' "$URL_FILE" | tail -n 1 || true)"
    fi
    if [[ -z "$url" && -f "$HOME_URL" ]]; then
      url="$(grep -oE 'https://[^[:space:]]+' "$HOME_URL" | tail -n 1 || true)"
    fi
    if [[ -n "$url" && "$(http_code "$url")" == "426" ]]; then
      break
    fi
    sleep 1
  done
fi

if [[ -n "$url" && -x "$PYTHON" && -f "$PUBLISH" ]]; then
  if [[ "$url" != "$(cat "$URL_FILE" 2>/dev/null || true)" ]]; then
    printf '%s\n' "$url" > "$URL_FILE"
  fi
  "$PYTHON" "$PUBLISH" >/dev/null || true
fi
