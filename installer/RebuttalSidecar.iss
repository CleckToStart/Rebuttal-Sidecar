#ifndef AppVersion
  #define AppVersion "1.2.0"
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
CloseApplications=force
RestartApplications=yes
ShowLanguageDialog=no
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousSetupType=yes
UsePreviousTasks=yes

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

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
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加任务："
Name: "contextmenu"; Description: "添加右键菜单：用 Rebuttal Sidecar 打开"; GroupDescription: "附加任务："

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
Filename: "{app}\RebuttalSidecar.exe"; Description: "立即启动 Rebuttal Sidecar"; Flags: nowait postinstall skipifsilent
Filename: "{app}\RebuttalSidecar.exe"; Flags: nowait postinstall; Check: ShouldAutoLaunchSilent

[UninstallRun]
Filename: "schtasks.exe"; Parameters: "/Delete /F /TN RebuttalSidecar_PatentReminder"; Flags: runhidden; RunOnceId: "RemoveReminderTask"

[Code]
const
  UninstallSubKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{B4A1E7F9-9C3A-4F6D-8F14-7B8A5C2E1D09}_is1';

function GetInstalledVersion(): string;
var
  Ver: string;
begin
  Result := '';
  if RegQueryStringValue(HKCU, UninstallSubKey, 'DisplayVersion', Ver) and (Ver <> '') then
  begin
    Result := Ver;
    Exit;
  end;
  if RegQueryStringValue(HKLM, UninstallSubKey, 'DisplayVersion', Ver) and (Ver <> '') then
  begin
    Result := Ver;
    Exit;
  end;
  if IsWin64 then
  begin
    if RegQueryStringValue(HKLM64, UninstallSubKey, 'DisplayVersion', Ver) and (Ver <> '') then
    begin
      Result := Ver;
      Exit;
    end;
  end;
end;

function SplitNextNum(var S: string): Integer;
var
  DotPos: Integer;
  Token: string;
begin
  if S = '' then
  begin
    Result := 0;
    Exit;
  end;
  DotPos := Pos('.', S);
  if DotPos > 0 then
  begin
    Token := Copy(S, 1, DotPos - 1);
    Delete(S, 1, DotPos);
  end
  else
  begin
    Token := S;
    S := '';
  end;
  Result := StrToIntDef(Token, 0);
end;

function CompareVersionStrings(V1, V2: string): Integer;
var
  S1, S2: string;
  N1, N2: Integer;
begin
  S1 := V1;
  S2 := V2;
  if (Length(S1) > 0) and ((S1[1] = 'v') or (S1[1] = 'V')) then
    Delete(S1, 1, 1);
  if (Length(S2) > 0) and ((S2[1] = 'v') or (S2[1] = 'V')) then
    Delete(S2, 1, 1);
  while (S1 <> '') or (S2 <> '') do
  begin
    N1 := SplitNextNum(S1);
    N2 := SplitNextNum(S2);
    if N1 < N2 then
    begin
      Result := -1;
      Exit;
    end;
    if N1 > N2 then
    begin
      Result := 1;
      Exit;
    end;
  end;
  Result := 0;
end;

function ShouldAutoLaunchSilent(): Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:LAUNCHAFTER|0}') = '1');
end;

function InitializeSetup(): Boolean;
var
  InstalledVer: string;
  Cmp: Integer;
begin
  Result := True;
  InstalledVer := GetInstalledVersion();
  if InstalledVer <> '' then
  begin
    Cmp := CompareVersionStrings(InstalledVer, '{#AppVersion}');
    if (Cmp > 0) and (not WizardSilent) then
    begin
      if MsgBox(
        '检测到当前电脑已安装更新的版本 Rebuttal Sidecar v' + InstalledVer + '，而当前安装包为 v{#AppVersion}。' + #13#10#13#10 +
        '是否仍要降级覆盖安装？',
        mbConfirmation,
        MB_YESNO
      ) = IDNO then
      begin
        Result := False;
      end;
    end;
  end;
end;

procedure InitializeWizard();
var
  InstalledVer: string;
  Cmp: Integer;
begin
  InstalledVer := GetInstalledVersion();
  if InstalledVer <> '' then
  begin
    Cmp := CompareVersionStrings(InstalledVer, '{#AppVersion}');
    if Cmp < 0 then
    begin
      WizardForm.WelcomeLabel2.Caption :=
        '检测到当前电脑已安装旧版本 Rebuttal Sidecar v' + InstalledVer + '。' + #13#10#13#10 +
        '继续将自动关闭正在运行的程序并无损覆盖升级至 v{#AppVersion}，您原有的项目历史、个人配置与审稿数据将完整保留。';
    end
    else if Cmp = 0 then
    begin
      WizardForm.WelcomeLabel2.Caption :=
        '检测到当前电脑已安装相同版本 Rebuttal Sidecar v{#AppVersion}。' + #13#10#13#10 +
        '继续将执行覆盖修复安装或重新调整功能模块，您原有的项目历史与个人配置将完整保留。';
    end
    else
    begin
      WizardForm.WelcomeLabel2.Caption :=
        '检测到当前电脑已安装版本 Rebuttal Sidecar v' + InstalledVer + '。' + #13#10#13#10 +
        '继续将覆盖替换为 v{#AppVersion}，您原有的项目历史与个人配置将完整保留。';
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM RebuttalSidecar.exe /T /F', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(400);
  Result := '';
end;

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

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'RebuttalSidecar');
  end;
end;
