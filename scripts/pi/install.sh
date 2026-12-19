#!/usr/bin/env bash
# 把树莓派收成 TomChat 专用转发机：系统依赖、虚拟环境、systemd。
set -euo pipefail

ROOT="${TOMCHAT_ROOT:-/opt/tomchat}"
DATA="${TOMCHAT_DATA:-/var/lib/tomchat}"
SRC_DIR="$(cd "$(dirname "$0")/../.." && pwd)"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/install.sh" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
need_pkgs=()
for pkg in python3 python3-venv python3-pip ca-certificates curl rsync; do
  if ! dpkg -s "$pkg" >/dev/null 2>&1; then
    need_pkgs+=("$pkg")
  fi
done
if ((${#need_pkgs[@]})); then
  apt-get update
  apt-get install -y --no-install-recommends "${need_pkgs[@]}"
fi

if ! id tomchat >/dev/null 2>&1; then
  useradd --system --home "$ROOT" --shell /usr/sbin/nologin tomchat
fi

mkdir -p "$ROOT" "$DATA"
rsync -a --delete \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude 'data/*.db' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  --exclude 'docs/papers/' \
  --exclude 'prospectus/' \
  --exclude '中期汇报/' \
  --exclude 'v2/' \
  "$SRC_DIR/" "$ROOT/"

python3 -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/pip" install --no-cache-dir 'cryptography>=44.0.0' 'websockets>=12.0'

chown -R tomchat:tomchat "$ROOT" "$DATA"
chmod 750 "$DATA"

sed \
  -e "s|__TOMCHAT_ROOT__|${ROOT}|g" \
  -e "s|__TOMCHAT_DATA__|${DATA}|g" \
  "$SRC_DIR/scripts/pi/tomchat.service" > /etc/systemd/system/tomchat.service
chmod 644 /etc/systemd/system/tomchat.service
systemctl daemon-reload
systemctl enable tomchat.service
systemctl restart tomchat.service
bash "$SRC_DIR/scripts/pi/harden.sh"

echo "TomChat 已监听 0.0.0.0:8765"
systemctl --no-pager --full status tomchat.service || true
