; zandeck_installer.iss - Inno Setup 6 script for Zandeck Macro Pad Studio
; Compiles dist\Zandeck\ into installer_out\Zandeck-Setup.exe

#define MyAppName "Zandeck Studio"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Zandeck"
#define MyAppExeName "Zandeck.exe"

[Setup]
AppId={{8E9B3B4F-5F41-4A78-9C1B-7D3A6D6F4B21}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Zandeck Studio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Per-user install by default (no Admin UAC prompt required; user can still choose All Users)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=build\core_installer
OutputBaseFilename=Zandeck-Core-Setup
SetupIconFile=static\zandeck.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
; Uncompressed inner payload so zandeck_setup.spec compresses once (no double compression)
Compression=none
SolidCompression=no
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "autostart"; Description: "Launch Zandeck minimized to system tray when Windows starts"; GroupDescription: "Startup:"

[Files]
Source: "dist\Zandeck\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--uninstall"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ZandeckStudio"; ValueData: """{app}\{#MyAppExeName}"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  UninstKey: String;
  CustomCmd: String;
begin
  if CurStep = ssPostInstall then
  begin
    UninstKey := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E9B3B4F-5F41-4A78-9C1B-7D3A6D6F4B21}_is1';
    CustomCmd := '"' + ExpandConstant('{app}\{#MyAppExeName}') + '" --uninstall';
    RegWriteStringValue(HKEY_AUTO, UninstKey, 'UninstallString', CustomCmd);
  end;
end;
