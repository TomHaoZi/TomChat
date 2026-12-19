# 在 Windows 上打出 TomChat.exe，并压成 zip。
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = "python"
if (Get-Command py -ErrorAction SilentlyContinue) {
  $Python = "py"
}

& $Python -m venv .venv-pack
$VenvPython = Join-Path $Root ".venv-pack\Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r requirements.txt "pyinstaller>=6.11" pillow

$env:QT_QPA_PLATFORM = "offscreen"
& $VenvPython packaging\make_icon.py packaging\icon.png
& $VenvPython -c "from PIL import Image; Image.open('packaging/icon.png').save('packaging/TomChat.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"

if ($env:TOMCHAT_PUBLIC_URI) {
  Set-Content -Path packaging\public-uri.txt -Value $env:TOMCHAT_PUBLIC_URI -Encoding utf8
}

if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist) { Remove-Item -Recurse -Force dist }
& $VenvPython -m PyInstaller --noconfirm --clean packaging\tomchat.spec

New-Item -ItemType Directory -Force -Path dist\release | Out-Null
Compress-Archive -Path dist\TomChat -DestinationPath dist\release\TomChat-Windows.zip -Force
Write-Host "Windows 安装包：dist\release\TomChat-Windows.zip"
