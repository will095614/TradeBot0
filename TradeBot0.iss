; TradeBot0 installer (Inno Setup 6.7 or later). build_exe.ps1 compiles it.
;
; Installs for the current Windows user: no administrator prompt, and settings are
; always handled in the right account.
;
; Version: src/version.py (APP_VERSION) is the single source of truth. Bump
; MyAppVersion and VersionInfoVersion here to match it at release time.
#define MyAppVersion "V4.1.0"
#define MyAppPublisher "will095614"
#define MyAppURL "https://github.com/will095614/TradeBot0"
#define MyAppSupportURL "https://github.com/will095614/TradeBot0/issues"
#define MyAppUpdatesURL "https://github.com/will095614/TradeBot0/releases/tag/latest"
#define MyAppExeName "TradeBot0_Arena.exe"

#ifdef TestRoot
  ; Trial build for tests/test_installer.py. It has its own identity, data folder,
  ; and "old version", so it can never touch a real installation or its data.
  #define MyAppName "TradeBot0 Installer Test"
  #define AppGuid "7E57A000-0000-4000-8000-7B0757E57001"
  #define SourceDir TestRoot + "\app"
  #define UserDataDir TestRoot + "\userdata"
  #define CacheDir TestRoot + "\cache"
  #define RunningMutex "TradeBot0.InstallerTest.Running"
  #define LegacyRoot "HKCU"
  #define LegacyGuid "7E57A000-0000-4000-8000-7B0757E57002"
  #define LegacyVerb ""
  #define Packing "lzma2/fast"
#else
  #define MyAppName "TradeBot0"
  #define AppGuid "A21CE6E9-710C-4C80-B1A0-B1A4DF694A6E"
  #define SourceDir "dist\TradeBot0_Arena"
  #define UserDataDir "{userappdata}\TradeBot0"
  #define CacheDir "{localappdata}\TradeBot0"
  ; Held by the app while it runs (src/single_instance.py).
  #define RunningMutex "TradeBot0.QuantArena.Running"
  ; Versions up to 3.4.0 were installed for all users, as a 32-bit program.
  #define LegacyRoot "HKLM32"
  #define LegacyGuid AppGuid
  ; Setup asks for permission itself. The old uninstaller would ask from the
  ; background, where the prompt can stay hidden behind a flashing taskbar icon.
  #define LegacyVerb "runas"
  #define Packing "lzma2/ultra64"
#endif

; The setup window (installer\window): glass pages that run this installer unseen. Compiled
; with the C# compiler that is part of Windows; its WebView2 libraries come with pywebview.
#define WebViewLib SourcePath + ".venv\Lib\site-packages\webview\lib"
#define WindowDir SourcePath + "build\setup-window"
#expr Exec(GetEnv("ComSpec"), "/c if not exist """ + WindowDir + """ mkdir """ + WindowDir + """", SourcePath, 1, SW_HIDE)
#if Exec(GetEnv("WINDIR") + "\Microsoft.NET\Framework64\v4.0.30319\csc.exe", \
  "/nologo /warnaserror+ /target:winexe /platform:x64 /optimize+ /win32icon:src\gui\assets\app_icon.ico" + \
  " /r:System.Web.Extensions.dll /r:""" + WebViewLib + "\Microsoft.Web.WebView2.Core.dll"" /r:""" + WebViewLib + "\Microsoft.Web.WebView2.WinForms.dll""" + \
  " ""/out:" + WindowDir + "\SetupWindow.exe"" installer\window\SetupWindow.cs", SourcePath, 1, SW_HIDE) != 0
  #error SetupWindow.cs could not be compiled. Run the command above by hand to see why.
#endif

; Changes whenever TERMS.md does, so an update shows the terms only if they changed.
#define TermsHash GetSHA256OfFile("TERMS.md")

[Setup]
AppId={{{#AppGuid}}
AppName={#MyAppName}
AppVersion={#Copy(MyAppVersion, 2)}
; Numeric form of MyAppVersion (no V prefix) for the version resource.
VersionInfoVersion=4.1.0
VersionInfoDescription={#MyAppName} Setup
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppSupportURL}
AppUpdatesURL={#MyAppUpdatesURL}
AppContact={#MyAppSupportURL}

; TERMS.md, formatted by scripts/build_installer_assets.py.
InfoBeforeFile=installer\terms.rtf
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
AppMutex={#RunningMutex}
SetupLogging=yes

OutputDir=installer-output
OutputBaseFilename=TradeBot0Setup-{#MyAppVersion}
Compression={#Packing}
SolidCompression=yes

WizardStyle=modern dark polar includetitlebar hidebevels
WizardBackColor=#14263A
WizardImageFile=installer\wizard-side.png
WizardImageBackColor=#14263A
WizardSmallImageFile=src\gui\assets\app_icon.png
WizardSmallImageBackColor=#14263A
SetupIconFile=src\gui\assets\app_icon.ico
#ifndef TestRoot
; Windows looks at all icons again, so that shortcuts never keep showing an older logo
ChangesAssociations=yes
#endif
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WizardInfoBefore=Terms of use
InfoBeforeLabel=TradeBot0 is a simulation. It never places real-money trades.
InfoBeforeClickLabel=Click Next to accept these terms and continue.
ReadyLabel1=Setup is ready to install [name].
ReadyLabel2a=Click Install to start.
SetupAppRunningError=%1 is still open.%n%nClose it (Save & Exit keeps your session), then click OK to continue.
UninstallAppRunningError=%1 is still open.%n%nClose it, then click OK to continue.
FinishedHeadingLabel=[name] is ready
FinishedLabel=You can open it from the Start menu at any time.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Library files are replaced as a set, so nothing from an older version stays behind.
Type: filesandordirs; Name: "{app}\_internal"; Check: UpdatesInPlace
Type: filesandordirs; Name: "{app}\setup"; Check: UpdatesInPlace

[UninstallDelete]
; What the window compiled for the graphics card (src/gui/window_cache.py). It is no user data.
Type: filesandordirs; Name: "{#CacheDir}"
; The language chosen in the setup window, when the app has not been started since.
Type: files; Name: "{app}\setup\language.txt"

[Files]
; The setup window comes first, so it can be taken out quickly. It is installed too, for removing TradeBot0.
Source: "installer\window\setup.*"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "src\gui\assets\glass.*"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "src\gui\assets\words.js"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "src\gui\assets\picture.js"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "src\gui\assets\*.woff2"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "TERMS.md"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "translations\TERMS.*.md"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "{#WindowDir}\SetupWindow.exe"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "{#WebViewLib}\Microsoft.Web.WebView2.*.dll"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "{#WebViewLib}\runtimes\win-x64\native\WebView2Loader.dll"; DestDir: "{app}\setup"; Flags: ignoreversion

Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs solidbreak
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "PRIVACY.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "TERMS.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "TradeBot0.QuantArena"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; AppUserModelID: "TradeBot0.QuantArena"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  UninstallRoot = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\';
  WebView2Key = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

var
  OldDataPage: TInputOptionWizardPage;
  ReportedPercent: Integer;

{ --- What is already on this computer --------------------------------------- }

{ This installer's own earlier copy. Empty when there is none. }
function InstalledValue(const Name: String): String;
begin
  if not RegQueryStringValue(HKCU, UninstallRoot + '{{#AppGuid}}_is1', Name, Result) then
    Result := '';
end;

{ A copy made by version 3.4.0 or older, which lives in Program Files (x86). }
function LegacyValue(const Name: String): String;
begin
  if not RegQueryStringValue({#LegacyRoot}, UninstallRoot + '{{#LegacyGuid}}_is1', Name, Result) then
    Result := '';
end;

function LegacyInstalled(): Boolean;
begin
  Result := LegacyValue('UninstallString') <> '';
end;

function InstalledVersion(): String;
begin
  Result := InstalledValue('DisplayVersion');
  if Result = '' then
    Result := LegacyValue('DisplayVersion');
  if Copy(Result, 1, 1) = 'V' then
    Delete(Result, 1, 1);
end;

function IsUpdate(): Boolean;
begin
  Result := InstalledVersion() <> '';
end;

{ Guards the clean-up of _internal: only ever inside a folder we already own. }
function UpdatesInPlace(): Boolean;
begin
  Result := CompareText(InstalledValue('InstallLocation'), ExpandConstant('{app}\')) = 0;
end;

function HasWebView2(): Boolean;
var
  Version: String;
begin
  Result := (RegQueryStringValue(HKLM32, 'Software\' + WebView2Key, 'pv', Version)
    or RegQueryStringValue(HKCU, 'Software\' + WebView2Key, 'pv', Version))
    and (Version <> '') and (Version <> '0.0.0.0');
end;

{ --- The setup window ------------------------------------------------------- }

function PostMessage(Wnd: HWND; Msg: UINT; W, L: LongInt): BOOL; external 'PostMessageW@user32.dll stdcall';
function GetProp(Wnd: HWND; Name: String): LongInt; external 'GetPropW@user32.dll stdcall';
function IsWindow(Wnd: HWND): BOOL; external 'IsWindow@user32.dll stdcall';

function YesNo(const Value: Boolean): String;
begin
  Result := '0';
  if Value then
    Result := '1';
end;

{ Tells the window what is on this computer. Setup waits until it is closed. Removing cannot
  wait, because a second uninstaller, run by the window, needs the files this one holds.
  False when the window could not be shown; the ordinary pages take over then. }
function ShowWindow(const Folder, Mode, Program_: String; const Wait: TExecWait): Boolean;
var
  Facts: array of String;
  Dir, Old, OldTitle, Tasks, Size: String;
  Bytes: Cardinal;
  Code: Integer;
begin
  Dir := ExpandConstant('{param:DIR|}');
  if Dir = '' then
    Dir := InstalledValue('InstallLocation');
  if Dir = '' then
    Dir := ExpandConstant('{autopf}\{#MyAppName}');
  if LegacyInstalled() and (Mode <> 'remove') then
  begin
    Old := RemoveQuotes(LegacyValue('UninstallString'));
    OldTitle := '{#MyAppName} ' + LegacyValue('DisplayVersion');
    if Pos('desktopicon', LegacyValue('Inno Setup: Selected Tasks')) = 0 then
      Tasks := '!desktopicon';
  end;
  if RegQueryDWordValue(HKCU, UninstallRoot + '{{#AppGuid}}_is1', 'EstimatedSize', Bytes) then
    Size := IntToStr((Bytes + 512) div 1024) + ' MB';
  Facts := [
    'mode=' + Mode, 'name={#MyAppName}', 'to={#Copy(MyAppVersion, 2)}', 'from=' + InstalledVersion(),
    'dir=' + RemoveBackslashUnlessRoot(Dir), 'exe={#MyAppExeName}', 'setup=' + Program_, 'mutex={#RunningMutex}',
    'userdata=' + ExpandConstant('{#UserDataDir}'), 'data=' + YesNo((Mode <> 'update') and DirExists(ExpandConstant('{#UserDataDir}'))),
    'terms=' + YesNo(InstalledValue('Inno Setup CodeFile: Terms') = '{#TermsHash}'), 'tasks=' + Tasks, 'size=' + Size,
    'oldRemover=' + Old, 'oldDir=' + RemoveBackslash(ExtractFilePath(Old)), 'oldVerb={#LegacyVerb}', 'oldTitle=' + OldTitle];
  Result := SaveStringsToUTF8File(Folder + '\facts.txt', Facts, False)
    and Exec(Folder + '\SetupWindow.exe', '"' + Folder + '\facts.txt"', Folder, SW_SHOWNORMAL, Wait, Code)
    and ((Wait = ewNoWait) or (Code = 0));
  Log('Setup window shown: ' + YesNo(Result));
end;

{ The window that runs this copy of Setup. 0 when there is none. }
function OwnerWindow(): HWND;
begin
  Result := StrToIntDef(ExpandConstant('{param:WINDOW|0}'), 0);
end;

function InitializeSetup(): Boolean;
var
  Mode: String;
begin
  Result := True;
  if OwnerWindow() <> 0 then
    Exit;
  if CheckForMutexes('{#RunningMutex}.Setup') then
  begin
    SuppressibleMsgBox(FmtMessage(SetupMessage(msgSetupAppRunningError), ['{#MyAppName} Setup']), mbError, MB_OK, IDOK);
    Result := False;
    Exit;
  end;
  CreateMutex('{#RunningMutex}.Setup');
  if WizardSilent() or not HasWebView2() then
    Exit;
  Mode := 'install';
  if IsUpdate() then
    Mode := 'update';
  ExtractTemporaryFiles('{app}\setup\*');
  Result := not ShowWindow(ExpandConstant('{tmp}\') + '{app}\setup', Mode, ExpandConstant('{srcexe}'), ewWaitUntilTerminated);
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Percent: Integer;
begin
  if (OwnerWindow() = 0) or (MaxProgress <= 0) then
    Exit;
  { Called thousands of times: telling the window each time would keep it too busy to listen. }
  Percent := Round(100.0 * CurProgress / MaxProgress);
  if Percent <> ReportedPercent then
    PostMessage(OwnerWindow(), $8001, Percent, 0);
  ReportedPercent := Percent;
  if GetProp(OwnerWindow(), 'TradeBot0.Cancel') <> 0 then
  begin
    { The button does nothing while its window is hidden, so show that window off the screen. }
    WizardForm.Left := -32000;
    WizardForm.Visible := True;
    WizardForm.CancelButton.OnClick(nil);
  end;
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  Confirm := OwnerWindow() = 0;
end;

{ Where the window runs while the folder it was installed in is removed. }
function WindowCopy(): String;
begin
  Result := GetTempDir() + '{#MyAppName} Setup';
end;

function InitializeUninstall(): Boolean;
var
  Source: String;
  Found: TFindRec;
begin
  Result := True;
  Source := ExpandConstant('{app}\setup\');
  if UninstallSilent() or (Pos('/ORDINARY', GetCmdTail()) > 0) or not HasWebView2()
    or not ForceDirectories(WindowCopy()) or not FindFirst(Source + '*', Found) then
    Exit;
  try
    repeat
      CopyFile(Source + Found.Name, AddBackslash(WindowCopy()) + Found.Name, False);
    until not FindNext(Found);
  finally
    FindClose(Found);
  end;
  Result := not ShowWindow(WindowCopy(), 'remove', ExpandConstant('{uninstallexe}'), ewNoWait);
end;

{ Clears away the copy of the window as soon as it has been closed. }
procedure DeinitializeUninstall();
var
  Tries: Integer;
begin
  if OwnerWindow() = 0 then
    Exit;
  while IsWindow(OwnerWindow()) do
    Sleep(200);
  for Tries := 1 to 40 do
    if DirExists(WindowCopy()) and not DelTree(WindowCopy(), True, True, True) then
      Sleep(250);
end;

{ --- Pages of the ordinary wizard --------------------------------------------- }

procedure InitializeWizard();
begin
  if (not IsUpdate()) and DirExists(ExpandConstant('{#UserDataDir}')) then
  begin
    OldDataPage := CreateInputOptionPage(wpSelectTasks,
      'Existing data found',
      'Settings and trading history from an earlier install are still on this computer.',
      'They are kept unless you choose to start fresh.',
      False, False);
    OldDataPage.Add('Start fresh: delete saved settings, API key, and trading history');
    OldDataPage.Values[0] := False;
  end;
end;

{ An update keeps its folder, shortcuts, and data, so it does not ask again. }
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := ((PageID = wpInfoBefore) and (GetPreviousData('Terms', '') = '{#TermsHash}'))
    or ((PageID = wpSelectTasks) and IsUpdate());
end;

{ An update from an old version also keeps the choice of desktop shortcut made there.
  Done on the last page because the list of tasks is filled in on the way to it. }
procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpReady) and LegacyInstalled()
    and (Pos('desktopicon', LegacyValue('Inno Setup: Selected Tasks')) = 0) then
    WizardSelectTasks('!desktopicon');
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Terms', '{#TermsHash}');
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo;
  if IsUpdate() then
  begin
    if InstalledVersion() = '{#Copy(MyAppVersion, 2)}' then
      Result := 'Reinstall version ' + InstalledVersion() + ':'
    else
      Result := 'Update from version ' + InstalledVersion() + ' to {#Copy(MyAppVersion, 2)}:';
    Result := Result + NewLine + Space + 'Your settings, API key, and trading history are kept.'
      + NewLine + NewLine + MemoDirInfo;
  end
  else if MemoTasksInfo <> '' then
    Result := Result + NewLine + NewLine + MemoTasksInfo;
  if (OldDataPage <> nil) and OldDataPage.Values[0] then
    Result := Result + NewLine + NewLine + 'Existing data:' + NewLine
      + Space + 'Saved settings, API key, and trading history will be deleted.';
  if LegacyInstalled() then
    Result := Result + NewLine + NewLine + 'Previous version:' + NewLine
      + Space + 'Removed first. Windows will ask for permission, because it was installed for all users.';
  if not HasWebView2() then
    Result := Result + NewLine + NewLine + 'Also needed:' + NewLine
      + Space + 'Microsoft Edge WebView2 Runtime. TradeBot0 offers the download on first start.';
end;

{ --- Installing ------------------------------------------------------------- }

{ Removing the old all-users copy first avoids two copies with two sets of
  shortcuts. Its uninstaller leaves user data alone when it runs silently. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code, Tries: Integer;
begin
  Result := '';
  if not LegacyInstalled() then
    Exit;

  { Old versions do not hold AppMutex, so look for their window instead. }
  while FindWindowByWindowName('{#MyAppName} ' + LegacyValue('DisplayVersion')) <> 0 do
    if SuppressibleMsgBox('TradeBot0 is still open.' + #13#10#13#10
      + 'Close it (Save & Exit keeps your session), then click Retry.',
      mbInformation, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
    begin
      Result := 'TradeBot0 is still open. Close it, then run Setup again.';
      Exit;
    end;

  Log('Removing the previous all-users version');
  if ShellExec('{#LegacyVerb}', RemoveQuotes(LegacyValue('UninstallString')),
    '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) then
  begin
    { Its last clean-up steps can outlive the process we waited for. }
    for Tries := 1 to 20 do
      if LegacyInstalled() then
        Sleep(250);
  end
  else
    Log('It was not removed, code ' + IntToStr(Code));

  if LegacyInstalled() then
    Result := 'The previous version of TradeBot0 is still installed, so nothing was changed.' + #13#10#13#10
      + 'Run Setup again and allow the change when Windows asks, or remove TradeBot0 in '
      + 'Settings > Apps first. Your settings and trading history are kept either way.';
end;

procedure DeleteUserData();
begin
  if not DelTree(ExpandConstant('{#UserDataDir}'), True, True, True) then
    SuppressibleMsgBox('Some TradeBot0 files could not be deleted because another program is using them.' + #13#10#13#10
      + 'You can delete this folder yourself:' + #13#10 + ExpandConstant('{#UserDataDir}'),
      mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssInstall then
    Exit;
  if (ExpandConstant('{param:WIPE|0}') = '1') or ((OldDataPage <> nil) and OldDataPage.Values[0]) then
    DeleteUserData();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep <> usPostUninstall) or not DirExists(ExpandConstant('{#UserDataDir}')) then
    Exit;
  if UninstallSilent() then
  begin
    if ExpandConstant('{param:WIPE|0}') = '1' then
      DeleteUserData();
  end
  else if MsgBox('Also delete your settings, saved API key, trading history, and logs?' + #13#10#13#10
      + 'Choose No if you plan to install TradeBot0 again.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DeleteUserData();
end;
