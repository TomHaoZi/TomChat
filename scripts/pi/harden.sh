#!/usr/bin/env bash
# 让树莓派断电再上电后自动恢复 TomChat。不改 Wi-Fi 密码，也不动聊天数据。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/harden.sh" >&2
  exit 1
fi

HOSTNAME_SHORT="${TOMCHAT_HOSTNAME:-tomchat}"

hostnamectl set-hostname "$HOSTNAME_SHORT"
# cloud-init 默认会在开机时改回旧主机名。
if [[ -d /etc/cloud/cloud.cfg.d ]]; then
  printf 'preserve_hostname: true\n' > /etc/cloud/cloud.cfg.d/99-preserve-hostname.cfg
fi
if grep -qE '^127\.0\.1\.1[[:space:]]' /etc/hosts; then
  sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t${HOSTNAME_SHORT}/" /etc/hosts
else
  printf '127.0.1.1\t%s\n' "$HOSTNAME_SHORT" >> /etc/hosts
fi

# 禁止休眠。树莓派没有可靠的睡眠唤醒，断电恢复靠正常开机。
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target

# 关掉 Wi-Fi 省电，避免空闲后掉线，看起来像服务器自己停了。
install -d /etc/NetworkManager/conf.d
cat > /etc/NetworkManager/conf.d/99-tomchat-wifi.conf << 'EOF'
[connection]
wifi.powersave = 2
EOF

IFACE=""
if command -v iw >/dev/null 2>&1; then
  IFACE="$(iw dev 2>/dev/null | awk '/Interface/ {print $2; exit}')"
fi
if [[ -n "${IFACE}" ]]; then
  iw dev "$IFACE" set power_save off || true
fi

# 开机就连回原来的 Wi-Fi，并等网络真正可用。
if command -v nmcli >/dev/null 2>&1; then
  systemctl enable NetworkManager.service NetworkManager-wait-online.service
  while IFS=: read -r name type; do
    if [[ "$type" == "802-11-wireless" || "$type" == "wifi" ]]; then
      nmcli connection modify "$name" connection.autoconnect yes connection.autoconnect-priority 100 || true
    fi
  done < <(nmcli -t -f NAME,TYPE connection show)
fi

mkdir -p /etc/systemd/system/tomchat.service.d
cat > /etc/systemd/system/tomchat.service.d/restart.conf << 'EOF'
[Unit]
StartLimitIntervalSec=0

[Service]
Restart=always
RestartSec=1
EOF

unit_installed() {
  systemctl list-unit-files --no-legend "$1" 2>/dev/null | grep -q "^$1"
}

for unit in tomchat-lhr.service tomchat-tunnel.service tomchat-tunnel-url.service; do
  if unit_installed "$unit" && systemctl is-enabled --quiet "$unit"; then
    mkdir -p "/etc/systemd/system/${unit}.d"
    cat > "/etc/systemd/system/${unit}.d/restart.conf" << 'EOF'
[Unit]
StartLimitIntervalSec=0

[Service]
Restart=always
RestartSec=3
EOF
  fi
done

if unit_installed avahi-daemon.service; then
  systemctl enable --now avahi-daemon.service || true
fi

systemctl enable ssh.service tomchat.service
if systemctl list-unit-files --no-legend tomchat-watch.timer 2>/dev/null | grep -q '^tomchat-watch.timer'; then
  systemctl enable --now tomchat-watch.timer
fi
if systemctl list-unit-files --no-legend tomchat-publish.service 2>/dev/null | grep -q '^tomchat-publish.service'; then
  systemctl enable --now tomchat-publish.service
fi

systemctl daemon-reload
systemctl restart tomchat.service
# 只拉起当前已经启用的穿透，避免把已经换掉的旧隧道重新打开。
for unit in tomchat-lhr.service tomchat-tunnel.service tomchat-tunnel-url.service; do
  if unit_installed "$unit" && systemctl is-enabled --quiet "$unit"; then
    systemctl restart "$unit"
  fi
done

echo "已设置开机自启。主机名：${HOSTNAME_SHORT}"
systemctl is-enabled tomchat.service ssh.service
systemctl is-active tomchat.service
