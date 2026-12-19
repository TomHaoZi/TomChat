#!/usr/bin/env bash
# 清掉树莓派上与 TomChat 无关的旧服务、旧目录和桌面组件，保留 SSH 与网络。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/cleanup.sh" >&2
  exit 1
fi

OLD_UNITS=(
  ecnuchat-lan.service
  ecnuchat-tunnel.service
  ecnuchat-cn.service
  tomchat-tunnel.service
  wayvnc.service
  wayvnc-control.service
  cups.service
  cups-browsed.service
  bluetooth.service
  lightdm.service
)

for unit in "${OLD_UNITS[@]}"; do
  systemctl disable --now "$unit" >/dev/null 2>&1 || true
done

pkill -f '/opt/ecnuchat-' || true
pkill -f 'tailscaled' || true
pkill -f 'cpolar' || true
pkill -f 'cloudflared tunnel' || true
pkill -f 'python3 -m src.server' || true

if command -v nft >/dev/null 2>&1; then
  nft delete table inet ecnuchat_tunnel >/dev/null 2>&1 || true
fi

rm -rf \
  /opt/ecnuchat-lan \
  /opt/ecnuchat-tunnel \
  /opt/ecnuchat-cn \
  /opt/WidevineCdm \
  /var/lib/ecnuchat-lan \
  /var/lib/ecnuchat-tunnel \
  /run/ecnuchat-tunnel \
  /etc/systemd/system/ecnuchat-lan.service \
  /etc/systemd/system/ecnuchat-tunnel.service \
  /etc/systemd/system/ecnuchat-cn.service

# 专用转发机不需要桌面。SSH 与 Wi-Fi 保留。
systemctl set-default multi-user.target >/dev/null 2>&1 || true
systemctl disable --now lightdm.service >/dev/null 2>&1 || true

apt-get clean >/dev/null 2>&1 || true
journalctl --vacuum-size=20M >/dev/null 2>&1 || true
systemctl daemon-reload

echo "旧 ECNUchat / 桌面 / 穿透残留已清理。SSH 与网络保留。"
df -h /
free -h
