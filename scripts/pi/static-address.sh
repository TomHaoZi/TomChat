#!/usr/bin/env bash
# 把当前 Wi-Fi 改成固定 IPv4。必须传入地址、前缀、网关和 DNS。
# 不改 Wi-Fi 名称和密码。改完后 SSH 要改连新地址。
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "请用 sudo 运行：sudo bash scripts/pi/static-address.sh <地址> <前缀> <网关> <DNS>" >&2
  exit 1
fi

ADDR="${1:-}"
PREFIX="${2:-}"
GATEWAY="${3:-}"
DNS="${4:-}"

if [[ -z "$ADDR" || -z "$PREFIX" || -z "$GATEWAY" || -z "$DNS" ]]; then
  echo "用法：sudo bash scripts/pi/static-address.sh 192.168.0.8 24 192.168.0.1 192.168.0.1" >&2
  echo "当前这台派使用的就是这个地址。" >&2
  exit 1
fi

if ! command -v nmcli >/dev/null 2>&1; then
  echo "这台机器不是 NetworkManager，先不要改地址。" >&2
  exit 1
fi

CONN="$(nmcli -t -f NAME,TYPE connection show --active | awk -F: '$2=="802-11-wireless" || $2=="wifi" {print $1; exit}')"
if [[ -z "$CONN" ]]; then
  echo "没有找到正在使用的 Wi-Fi 连接。" >&2
  exit 1
fi

OLD_METHOD="$(nmcli -g ipv4.method connection show "$CONN")"
OLD_ADDR="$(nmcli -g ipv4.addresses connection show "$CONN")"
OLD_GATEWAY="$(nmcli -g ipv4.gateway connection show "$CONN")"
OLD_DNS="$(nmcli -g ipv4.dns connection show "$CONN")"
OLD_AUTO="$(nmcli -g connection.autoconnect connection show "$CONN")"

restore_connection() {
  nmcli connection modify "$CONN" \
    ipv4.method "$OLD_METHOD" \
    ipv4.addresses "$OLD_ADDR" \
    ipv4.gateway "$OLD_GATEWAY" \
    ipv4.dns "$OLD_DNS" \
    connection.autoconnect "$OLD_AUTO" || true
  nmcli connection up "$CONN" || true
}

nmcli connection modify "$CONN" \
  ipv4.method manual \
  ipv4.addresses "${ADDR}/${PREFIX}" \
  ipv4.gateway "$GATEWAY" \
  ipv4.dns "$DNS" \
  ipv4.ignore-auto-dns yes \
  connection.autoconnect yes

if ! nmcli connection up "$CONN"; then
  echo "新地址没能启用，已恢复原来的网络配置。" >&2
  restore_connection
  exit 1
fi
echo "固定地址已设为 ${ADDR}/${PREFIX}，网关 ${GATEWAY}"
ip -4 addr show
ip route
