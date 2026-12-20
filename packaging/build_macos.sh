#!/usr/bin/env bash
# 在 macOS 上打出可直接打开的 TomChat.app，并压成 zip。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-python3.12}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  PYTHON=python3
fi

"$PYTHON" -m venv .venv-pack
# shellcheck disable=SC1091
source .venv-pack/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt 'pyinstaller>=6.11'
# iCloud 同步目录会给文件打上 hidden 标记，Qt 扫描插件目录时会跳过它们。
chflags -R nohidden .venv-pack

export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
python packaging/make_icon.py packaging/icon.png

ICONSET="packaging/TomChat.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" packaging/icon.png --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" packaging/icon.png --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o packaging/TomChat.icns

if [[ -n "${TOMCHAT_PUBLIC_URI:-}" ]]; then
  printf '%s\n' "$TOMCHAT_PUBLIC_URI" > packaging/public-uri.txt
else
  : > packaging/public-uri.txt
fi

rm -rf build dist
# 钉住部署目标，避免本机 SDK 把启动器编得比声明更高。
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"
pyinstaller --noconfirm --clean packaging/tomchat.spec

mkdir -p dist/release
python packaging/check_macos_minos.py dist/TomChat.app
# 启动后马上退出就是闪退。打进压缩包之前先确认窗口程序能站住。
dist/TomChat.app/Contents/MacOS/TomChat --self-check
dist/TomChat.app/Contents/MacOS/TomChat >/tmp/tomchat-launch.log 2>&1 &
APP_PID=$!
sleep 4
if ! kill -0 "$APP_PID" 2>/dev/null; then
  echo "TomChat 启动后立刻退出" >&2
  cat /tmp/tomchat-launch.log >&2 || true
  exit 1
fi
kill "$APP_PID" 2>/dev/null || true
wait "$APP_PID" 2>/dev/null || true
ditto -c -k --keepParent dist/TomChat.app dist/release/TomChat-macOS.zip

# 用户拿到的是压缩包。解开它，对解出来的程序再自检一遍。
UNZIPPED="$(mktemp -d)"
ditto -x -k dist/release/TomChat-macOS.zip "$UNZIPPED"
"$UNZIPPED/TomChat.app/Contents/MacOS/TomChat" --self-check
rm -rf "$UNZIPPED"
echo "macOS 安装包：dist/release/TomChat-macOS.zip"
