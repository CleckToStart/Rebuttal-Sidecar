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

[Types]
Name: "full"; Description: "完整安装（论文管理 + 专利管理）"
Name: "paper_only"; Description: "仅安装论文管理工作台"
Name: "patent_only"; Description: "仅安装专利管理工作台"
Name: "custom"; Description: "自定义功能模块"; Flags: iscustom

[Components]
Name: "core"; Description: "核心桌面引擎、内置终端与 MCP 协同服务（必选）"; Types: full paper_only patent_only custom; Flags: fixed
Name: "paper"; Description: "论文管理工作台（科研三文档、LaTeX 沙盒编译、latexdiff、PDF.js 审阅、审稿看板）"; Types: full paper_only
Name: "patent"; Description: "专利管理工作台（交底书 Word 导出、代理批注红线、附图/表格、年费提醒）"; Types: full patent_only

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut (创建桌面快捷方式)"; GroupDescription: "Additional tasks:"
Name: "contextmenu"; Description: "Add Explorer right-click menu: 用 Rebuttal Sidecar 打开"; GroupDescription: "Additional tasks:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "web\pdfjs\*,skills\*"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "{#SourceDir}\web\pdfjs\*"; DestDir: "{app}\web\pdfjs"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: paper
Source: "{#SourceDir}\skills\*"; DestDir: "{app}\skills"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: paper

[InstallDelete]
Type: filesandordirs; Name: "{app}\web\pdfjs"; Check: not WizardIsComponentSelected('paper')
Type: filesandordirs; Name: "{app}\skills"; Check: not WizardIsComponentSelected('paper')

[UninstallDelete]
Type: files; Name: "{app}\features.json"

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

[Code]
function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpSelectComponents then
  begin
    if (not WizardIsComponentSelected('paper')) and (not WizardIsComponentSelected('patent')) then
    begin
      MsgBox('请至少选择「论文管理工作台」或「专利管理工作台」中的一项。', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure WriteFeaturesManifest();
var
  PaperStr, PatentStr, JsonStr: string;
begin
  if WizardIsComponentSelected('paper') then
    PaperStr := 'true'
  else
    PaperStr := 'false';
  if WizardIsComponentSelected('patent') then
    PatentStr := 'true'
  else
    PatentStr := 'false';
  JsonStr := '{' + #13#10 +
    '  "paper": ' + PaperStr + ',' + #13#10 +
    '  "patent": ' + PatentStr + ',' + #13#10 +
    '  "installed_via": "installer",' + #13#10 +
    '  "installer_version": "{#AppVersion}"' + #13#10 +
    '}' + #13#10;
  SaveStringToFile(ExpandConstant('{app}\features.json'), JsonStr, False);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WriteFeaturesManifest();
  end;
end;
