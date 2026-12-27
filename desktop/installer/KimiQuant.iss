[Setup]
AppId=KimiQuant.Bridge.Extreme
AppName=KimiQuant Bridge
AppVersion=0.3.1
DefaultDirName={localappdata}\Programs\KimiQuantExtreme
DefaultGroupName=KimiQuant Bridge
OutputDir=..\dist
OutputBaseFilename=KimiQuant-Setup-0.3.1
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\KimiQuant.exe
SetupIconFile=..\assets\kimiquant.ico
CloseApplications=no

[InstallDelete]
Type: files; Name: "{autodesktop}\KimiQuant Bridge 极致精简版.lnk"

[Files]
Source: "..\dist\KimiQuant.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\穿透模式使用说明.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\KimiQuant Bridge"; Filename: "{app}\KimiQuant.exe"
Name: "{autodesktop}\KimiQuant Bridge 穿透模式"; Filename: "{app}\KimiQuant.exe"

[Run]
Filename: "{app}\KimiQuant.exe"; Description: "打开 KimiQuant Bridge"; Flags: nowait postinstall skipifsilent unchecked
