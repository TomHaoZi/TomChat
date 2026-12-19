# 在 Windows 上打出可直接安装的 TomChat-Setup.exe，并保留免安装压缩包。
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

$PublicUriPath = Join-Path $Root "packaging\public-uri.txt"
if ($env:TOMCHAT_PUBLIC_URI) {
  $Utf8 = New-Object System.Text.UTF8Encoding $false
  [System.IO.File]::WriteAllText($PublicUriPath, $env:TOMCHAT_PUBLIC_URI.Trim() + "`n", $Utf8)
} else {
  $Utf8 = New-Object System.Text.UTF8Encoding $false
  [System.IO.File]::WriteAllText($PublicUriPath, "", $Utf8)
}

if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist) { Remove-Item -Recurse -Force dist }
& $VenvPython -m PyInstaller --noconfirm --clean packaging\tomchat.spec

$Readme = Get-Content -Raw -Encoding UTF8 (Join-Path $Root "packaging\windows-readme.txt")
$Utf8Bom = New-Object System.Text.UTF8Encoding $true
[System.IO.File]::WriteAllText((Join-Path $Root "dist\TomChat\使用说明.txt"), $Readme, $Utf8Bom)

New-Item -ItemType Directory -Force -Path dist\release | Out-Null
Compress-Archive -Path dist\TomChat -DestinationPath dist\release\TomChat-Windows.zip -Force

$IsccCandidates = @(
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
  throw "没有找到 Inno Setup，无法生成 TomChat-Setup.exe"
}
& $Iscc (Join-Path $Root "packaging\windows-setup.iss")
if (-not (Test-Path (Join-Path $Root "dist\release\TomChat-Setup.exe"))) {
  throw "TomChat-Setup.exe 没有生成"
}
Write-Host "Windows 安装包：dist\release\TomChat-Setup.exe"
Write-Host "Windows 运行包：dist\release\TomChat-Windows.zip"
