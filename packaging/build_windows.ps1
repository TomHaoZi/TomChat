# 在 Windows 上打出可直接安装的 TomChat-Setup.exe。
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# 只用当前 PATH 上的 python。不要调用 py，否则可能拿到更新的解释器。
$Python = "python"
& $Python -c "import sys; print(sys.version); raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) {
  throw "Windows 安装包必须用 Python 3.12 打包"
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

$PyHome = & $VenvPython -c "import sys; print(sys.base_prefix)"
$Abi3t = Join-Path $PyHome "abi3t-compat"
if (Test-Path $Abi3t) {
  $env:PATH = "$Abi3t;$PyHome;$env:PATH"
} else {
  $env:PATH = "$PyHome;$env:PATH"
}
& $VenvPython -m PyInstaller --noconfirm --clean packaging\tomchat.spec

$Internal = Join-Path $Root "dist\TomChat\_internal"
foreach ($Name in @("python3.dll", "python3t.dll")) {
  $Target = Join-Path $Internal $Name
  if (Test-Path $Target) { continue }
  $Sources = @(
    (Join-Path $PyHome $Name),
    (Join-Path $PyHome "DLLs\$Name"),
    (Join-Path $Abi3t $Name)
  )
  $Found = $Sources | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($Found) {
    Copy-Item $Found $Target
  }
}
if (-not (Test-Path (Join-Path $Internal "python3.dll"))) {
  throw "打包结果缺少 python3.dll，Windows 上无法加载加密模块"
}
$Rust = Join-Path $Internal "cryptography\hazmat\bindings\_rust.pyd"
if (-not (Test-Path $Rust)) {
  throw "打包结果缺少 cryptography 的 _rust.pyd"
}

# 把运行库放进程序目录。没装过这些库的电脑也能直接打开。
$RuntimeNames = @(
  "vcruntime140.dll",
  "vcruntime140_1.dll",
  "msvcp140.dll",
  "msvcp140_1.dll",
  "msvcp140_2.dll",
  "concrt140.dll"
)
$RuntimeDirs = @(
  $Internal,
  (Join-Path $Internal "cryptography\hazmat\bindings")
)
foreach ($Name in $RuntimeNames) {
  $Source = Join-Path $env:SystemRoot "System32\$Name"
  if (-not (Test-Path $Source)) { continue }
  foreach ($Dir in $RuntimeDirs) {
    Copy-Item $Source (Join-Path $Dir $Name) -Force
  }
}
foreach ($Name in @("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "python3.dll")) {
  if (-not (Test-Path (Join-Path $Internal $Name))) {
    throw "打包结果缺少 $Name"
  }
}

function Invoke-SelfCheck([string]$Exe, [string]$Label) {
  $Log = Join-Path $env:TEMP "tomchat-self-check-$Label.txt"
  if (Test-Path $Log) { Remove-Item -Force $Log }
  $env:TOMCHAT_SELF_CHECK_LOG = $Log
  $Check = Start-Process -FilePath $Exe -ArgumentList "--self-check" -Wait -PassThru
  Remove-Item Env:\TOMCHAT_SELF_CHECK_LOG
  if (Test-Path $Log) { Get-Content -Encoding UTF8 $Log | Write-Host }
  if ($Check.ExitCode -ne 0) {
    throw "$Label 的 TomChat.exe 自检失败，退出码 $($Check.ExitCode)"
  }
}

Invoke-SelfCheck (Join-Path $Root "dist\TomChat\TomChat.exe") "打包目录"

$Readme = Get-Content -Raw -Encoding UTF8 (Join-Path $Root "packaging\windows-readme.txt")
$Utf8Bom = New-Object System.Text.UTF8Encoding $true
[System.IO.File]::WriteAllText((Join-Path $Root "dist\TomChat\使用说明.txt"), $Readme, $Utf8Bom)

New-Item -ItemType Directory -Force -Path dist\release | Out-Null

$Redist = Join-Path $Root "packaging\vc_redist.x64.exe"
if (-not (Test-Path $Redist)) {
  Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile $Redist
}
if (-not (Test-Path $Redist)) {
  throw "没有下载到运行库安装程序"
}

$IsccCandidates = @(
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$Iscc = $IsccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) {
  throw "没有找到 Inno Setup，无法生成 TomChat-Setup.exe"
}
& $Iscc (Join-Path $Root "packaging\windows-setup.iss")
$Setup = Join-Path $Root "dist\release\TomChat-Setup.exe"
if (-not (Test-Path $Setup)) {
  throw "TomChat-Setup.exe 没有生成"
}

function Install-Silently([string]$Installer, [string]$Dir, [string]$Label) {
  # -Wait 也会等安装器自动打开的 TomChat 退出，导致后面的关闭和自检无法执行。
  Write-Host "开始安装：$Label"
  $Run = Start-Process -FilePath $Installer -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/NOICONS", "/MERGETASKS=!desktopicon", "/DIR=`"$Dir`"" -PassThru
  if (-not $Run.WaitForExit(300000)) {
    throw "$Label 安装超过 5 分钟未退出"
  }
  if ($Run.ExitCode -ne 0) {
    throw "$Label 安装失败，退出码 $($Run.ExitCode)"
  }
  # 安装完成后会自动打开 TomChat，检查前先关掉。
  Start-Sleep -Seconds 2
  $InstalledExe = Join-Path $Dir "TomChat.exe"
  Get-Process TomChat -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $InstalledExe } | Stop-Process -Force
}

function Uninstall-Silently([string]$Dir) {
  $Uninstall = Join-Path $Dir "unins000.exe"
  if (Test-Path $Uninstall) {
    Start-Process -FilePath $Uninstall -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait | Out-Null
  }
  if (Test-Path $Dir) { Remove-Item -Recurse -Force $Dir -ErrorAction SilentlyContinue }
}

# 用户拿到的是安装包，不是打包目录。全新安装一遍，再对装好的程序自检。
$InstallDir = Join-Path $env:TEMP "TomChat-install-check"
Uninstall-Silently $InstallDir
Install-Silently $Setup $InstallDir "全新安装"
Invoke-SelfCheck (Join-Path $InstallDir "TomChat.exe") "全新安装后"
Uninstall-Silently $InstallDir

# 老用户点「立即更新」，等于在旧版本上覆盖安装。先装上已发布的版本，再用新包覆盖。
$Previous = Join-Path $env:TEMP "TomChat-Setup-previous.exe"
try {
  Invoke-WebRequest -Uri "https://github.com/TomHaoZi/TomChat/releases/download/desktop/TomChat-Setup.exe" -OutFile $Previous
} catch {
  Write-Host "没有下载到已发布的旧版本，跳过覆盖安装检查：$_"
  $Previous = $null
}
if ($Previous -and (Test-Path $Previous)) {
  Install-Silently $Previous $InstallDir "旧版本"
  Install-Silently $Setup $InstallDir "覆盖更新"
  Invoke-SelfCheck (Join-Path $InstallDir "TomChat.exe") "覆盖更新后"
  Uninstall-Silently $InstallDir
}

# 下载页上的 TomChat-Windows.zip 里只放安装程序。以前放的是免安装目录，
# 很多人不解压就双击 TomChat.exe，结果报缺 DLL。
$ZipDir = Join-Path $env:TEMP "TomChat-zip"
if (Test-Path $ZipDir) { Remove-Item -Recurse -Force $ZipDir }
New-Item -ItemType Directory -Force -Path $ZipDir | Out-Null
Copy-Item $Setup (Join-Path $ZipDir "TomChat-Setup.exe")
Compress-Archive -Path (Join-Path $ZipDir "*") -DestinationPath dist\release\TomChat-Windows.zip -Force
Remove-Item -Recurse -Force $ZipDir
Write-Host "Windows 安装包：dist\release\TomChat-Setup.exe"
