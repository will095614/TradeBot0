; TradeBot0 installer (Inno Setup 6)
; Installs the standalone TradeBot0_Arena.exe to {autopf}\TradeBot0.
;
; Direct Google Gemini API integration via Python/aiohttp (no Node.js or
; local AI gateway runtime required). Users enter a single Gemini
; API key in the in-app Setup Wizard.
;
; Version: the single source of truth is src/version.py (APP_VERSION);
; keep MyAppVersion in sync with it at release time. Bump both per release.
#define MyAppName "TradeBot0"
#define MyAppVersion "V3.3.0"
#define MyAppPublisher "will095614"
#define MyAppURL "https://github.com/will095614/TradeBot0"
#define MyAppSupportURL "https://github.com/will095614/TradeBot0/issues"
#define MyAppUpdatesURL "https://github.com/will095614/TradeBot0/releases/tag/latest"
#define MyAppExeName "TradeBot0_Arena.exe"

[Setup]
AppId={{A21CE6E9-710C-4C80-B1A0-B1A4DF694A6E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
; Numeric form of MyAppVersion (no V prefix) for the version resource.
VersionInfoVersion=3.3.0
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppSupportURL}
AppUpdatesURL={#MyAppUpdatesURL}
AppContact={#MyAppSupportURL}
InfoBeforeFile=TERMS.md
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=installer-output
OutputBaseFilename=TradeBot0Setup-{#MyAppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=src\gui\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "PRIVACY.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "TERMS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "TradeBot0.QuantArena"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "TradeBot0.QuantArena"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  OldDataPage: TInputOptionWizardPage;
  OldDataFound: Boolean;

function OldDataExists(): Boolean;
begin
  Result := DirExists(ExpandConstant('{userappdata}\TradeBot0'));
end;

procedure InitializeWizard();
begin
  OldDataFound := OldDataExists();
  if OldDataFound then
  begin
    OldDataPage := CreateInputOptionPage(wpSelectTasks,
      'Old data found',
      'TradeBot0 data from a previous install was found on this computer.',
      'Your old data is kept by default. Check the box only if you want to remove it and start fresh.',
      False, False);
    OldDataPage.Add('Delete old TradeBot0 settings and trading history (from %APPDATA%\TradeBot0)');
    OldDataPage.Values[0] := False;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
  begin
    if OldDataFound and (OldDataPage <> nil) and OldDataPage.Values[0] then
    begin
      if not DelTree(ExpandConstant('{userappdata}\TradeBot0'), True, True, True) then
      begin
        SuppressibleMsgBox(
          'Some old TradeBot0 files in %APPDATA%\TradeBot0 could not be deleted (they may be locked by a running process). ' +
          'Close TradeBot0 and remove the folder manually if you want a completely fresh start.',
          mbError, MB_OK, IDOK);
      end;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent()) and OldDataExists() then
  begin
    if MsgBox(
      'Do you also want to delete your local TradeBot0 settings, stored Gemini API key, trading history, and logs in %APPDATA%\TradeBot0?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      if not DelTree(ExpandConstant('{userappdata}\TradeBot0'), True, True, True) then
      begin
        MsgBox(
          'Some TradeBot0 files in %APPDATA%\TradeBot0 could not be removed. You can delete that folder manually.',
          mbError, MB_OK);
      end;
    end;
  end;
end;
