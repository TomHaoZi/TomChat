; Windows 安装包。用户下载 TomChat-Setup.exe 后直接安装并打开，不必准备 Python 或源码。
#define MyAppName "TomChat"
#define MyAppVersion "1.0.0"
#define MyAppExeName "TomChat.exe"

[Setup]
AppId={{7C3E9A21-4B68-4F0D-9E15-A1C0B7D84E26}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=TomChat
DefaultDirName={autopf}\TomChat
DefaultGroupName=TomChat
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=..\dist\release
OutputBaseFilename=TomChat-Setup
SetupIconFile=TomChat.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
CloseApplications=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加选项:"; Flags: checkedonce

[Files]
Source: "..\dist\TomChat\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\packaging\vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{group}\TomChat"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\TomChat"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; StatusMsg: "正在安装缺少的运行库..."; Check: NeedsVCRedist; Flags: waituntilterminated
Filename: "{app}\{#MyAppExeName}"; Description: "打开 TomChat"; Flags: nowait postinstall skipifsilent

[Code]
function NeedsVCRedist: Boolean;
var
  Installed: Cardinal;
begin
  Result := True;
  if RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed) then
  begin
    if Installed = 1 then
      Result := False;
  end;
end;
