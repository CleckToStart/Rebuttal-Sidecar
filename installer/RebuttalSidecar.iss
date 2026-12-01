#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\RebuttalSidecar"
#endif

[Setup]
AppId={{B4A1E7F9-9C3A-4F6D-8F14-7B8A5C2E1D09}
AppName=Rebuttal Sidecar
AppVersion={#AppVersion}
AppVerName=Rebuttal Sidecar {#AppVersion}
AppPublisher=CleckToStart
AppPublisherURL=https://github.com/CleckToStart/Rebuttal-Sidecar
AppSupportURL=https://github.com/CleckToStart/Rebuttal-Sidecar
DefaultDirName={autopf}\RebuttalSidecar
DefaultGroupName=Rebuttal Sidecar
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\RebuttalSidecar.exe
OutputDir=..\dist
OutputBaseFilename=RebuttalSidecar-Setup-{#AppVersion}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut (创建桌面快捷方式)"; GroupDescription: "Additional tasks:"
Name: "contextmenu"; Description: "Add Explorer right-click menu: 用 Rebuttal Sidecar 打开"; GroupDescription: "Additional tasks:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Rebuttal Sidecar"; Filename: "{app}\RebuttalSidecar.exe"; AppUserModelID: "CleckToStart.RebuttalSidecar.Desktop"
Name: "{group}\卸载 Rebuttal Sidecar"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Rebuttal Sidecar"; Filename: "{app}\RebuttalSidecar.exe"; AppUserModelID: "CleckToStart.RebuttalSidecar.Desktop"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\CleckToStart.RebuttalSidecar.Desktop"; ValueType: string; ValueName: "DisplayName"; ValueData: "Rebuttal Sidecar"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\CleckToStart.RebuttalSidecar.Desktop"; ValueType: string; ValueName: "IconUri"; ValueData: "{app}\assets\icon.ico"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\shell\RebuttalSidecar"; ValueType: string; ValueName: ""; ValueData: "用 Rebuttal Sidecar 打开"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\shell\RebuttalSidecar"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\RebuttalSidecar.exe,0"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\shell\RebuttalSidecar\command"; ValueType: string; ValueName: ""; ValueData: """{app}\RebuttalSidecar.exe"" ""%1"""; Tasks: contextmenu; Flags: uninsdeletekey

Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\RebuttalSidecar"; ValueType: string; ValueName: ""; ValueData: "用 Rebuttal Sidecar 打开此目录"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\RebuttalSidecar"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\RebuttalSidecar.exe,0"; Tasks: contextmenu; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\Directory\Background\shell\RebuttalSidecar\command"; ValueType: string; ValueName: ""; ValueData: """{app}\RebuttalSidecar.exe"" ""%V"""; Tasks: contextmenu; Flags: uninsdeletekey

Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\RebuttalSidecar.exe"; ValueType: string; ValueName: ""; ValueData: "{app}\RebuttalSidecar.exe"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\App Paths\RebuttalSidecar.exe"; ValueType: string; ValueName: "Path"; ValueData: "{app}"; Flags: uninsdeletekey

[Run]
Filename: "{app}\RebuttalSidecar.exe"; Description: "Launch Rebuttal Sidecar now (立即启动)"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "schtasks.exe"; Parameters: "/Delete /F /TN RebuttalSidecar_PatentReminder"; Flags: runhidden; RunOnceId: "RemoveReminderTask"
