#ifndef BuildDir
  #error Specify the build directory using windows/build.py
#endif
#ifdef SmokeTest
  #define ProductId "CodexQuotaAlertPackagingTest"
  #define ProductName "Codex Alerts Packaging Test"
  #define TaskArgs "--self-test"
  #define SetupName "PackagingTest"
#else
  #define ProductId "CodexQuotaAlert"
  #define ProductName "Codex Telegram Usage Alert"
  #define TaskArgs "--watch"
  #define SetupName "CodexAlertsSetup"
#endif

[Setup]
AppId={#ProductId}
AppName={#ProductName}
AppVersion=1.0.0
AppPublisher=Codex Alerts contributors
AppPublisherURL=https://github.com/NaN-Error/codex-quota-alert
DefaultDirName={localappdata}\Programs\{#ProductId}
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#BuildDir}
OutputBaseFilename={#SetupName}
UninstallDisplayIcon={app}\CodexAlerts.exe
SetupIconFile={#BuildDir}\alerts.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
UsePreviousPrivileges=no

[Files]
Source: "{#BuildDir}\dist\CodexAlerts\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#ProductName}"; Filename: "{app}\CodexAlerts.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\CodexAlerts.exe"; Description: "Open Codex Alerts"; Flags: nowait postinstall skipifsilent

[Code]
const
  TaskName = '{#ProductName}';

var
  TaskFailed: Boolean;

function TaskService: Variant;
begin
  Result := CreateOleObject('Schedule.Service');
  Result.Connect;
end;

function FindTask(Folder: Variant; var Existing: Variant): Boolean;
var
  Tasks: Variant;
  I: Integer;
begin
  Result := False;
  Tasks := Folder.GetTasks(1);
  for I := 1 to Tasks.Count do
    if CompareText(Tasks.Item(I).Name, TaskName) = 0 then
    begin
      Existing := Tasks.Item(I);
      Result := True;
      Exit;
    end;
end;

function OwnedTask(Existing: Variant; AllowSource: Boolean): Boolean;
var
  ExecAction: Variant;
begin
  Result := False;
  if Existing.Definition.Actions.Count <> 1 then Exit;
  ExecAction := Existing.Definition.Actions.Item(1);
  Result := (CompareText(ExecAction.Path, ExpandConstant('{app}\CodexAlerts.exe')) = 0) and
            (ExecAction.Arguments = '{#TaskArgs}');
#ifndef SmokeTest
  if AllowSource and not Result then
    Result := (CompareText(ExecAction.Path,
               ExpandConstant('{localappdata}\CodexQuotaAlert\.venv\Scripts\pythonw.exe')) = 0) and
              (CompareText(ExecAction.Arguments,
               ExpandConstant('"{localappdata}\CodexQuotaAlert\codex_quota_alert.py" --watch')) = 0);
#endif
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Service, Existing: Variant;
begin
  Result := '';
  if FindWindowByWindowName(TaskName) <> 0 then
  begin
    Result := 'Close the Codex Alerts settings window, then try again.';
    Exit;
  end;
  try
    Service := TaskService;
    if FindTask(Service.GetFolder('\'), Existing) then
    begin
      if not OwnedTask(Existing, True) then
        Result := 'A different scheduled task already uses this name. Setup left it unchanged.'
      else if Existing.State = 4 then
        Result := 'A quota check is running. Wait for it to finish and try again.';
    end;
  except
    Result := 'Could not check Windows Task Scheduler. ' + GetExceptionMessage;
  end;
end;

procedure RegisterWatcher;
var
  Service, Folder, Existing, Network, Definition, Trigger, ExecAction, Registered: Variant;
  Identity: String;
  Enabled: Boolean;
begin
  Log('Connecting to Task Scheduler');
  Service := TaskService;
  Folder := Service.GetFolder('\');
  Enabled := True;
  Log('Checking for an existing task');
  if FindTask(Folder, Existing) then
  begin
    if not OwnedTask(Existing, True) then
      RaiseException('A different scheduled task already uses this name.');
    Enabled := Existing.Enabled;
  end;
  Log('Reading the interactive Windows identity');
  Network := CreateOleObject('WScript.Network');
  Identity := Network.UserDomain + '\' + Network.UserName;
  Log('Creating the task definition');
  Definition := Service.NewTask(0);
  Definition.RegistrationInfo.Description :=
    'Check Codex every 10 minutes, or every minute when a power action is enabled.';
  Definition.Principal.UserId := Identity;
  Definition.Principal.LogonType := 3;
  Definition.Principal.RunLevel := 0;
  Log('Configuring task settings');
  Definition.Settings.Enabled := Enabled;
  Definition.Settings.StartWhenAvailable := True;
  Definition.Settings.DisallowStartIfOnBatteries := False;
  Definition.Settings.StopIfGoingOnBatteries := False;
  Definition.Settings.MultipleInstances := 2;
  Definition.Settings.ExecutionTimeLimit := 'PT5M';
  Log('Setting the one-minute trigger');
  Trigger := Definition.Triggers.Create(1);
  Trigger.StartBoundary := GetDateTimeString('yyyy-mm-dd', '-', ':') + 'T00:00:00';
  Trigger.Repetition.Interval := 'PT1M';
  Log('Setting the executable action');
  ExecAction := Definition.Actions.Create(0);
  ExecAction.Path := ExpandConstant('{app}\CodexAlerts.exe');
  ExecAction.Arguments := '{#TaskArgs}';
  ExecAction.WorkingDirectory := ExpandConstant('{app}');
  Log('Registering the background check');
  { Use the interactive identity in the task XML. No stored credentials. }
  Registered := Folder.RegisterTask(TaskName, Definition.XmlText, 6, '', '', 3, '');
  Log('Task registered');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    TaskFailed := True;
    try
      RegisterWatcher;
      TaskFailed := False;
    except
      SuppressibleMsgBox('Windows could not register background checks. ' +
        'Check Task Scheduler and run Setup again. ' + GetExceptionMessage, mbError, MB_OK, IDOK);
    end;
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  if TaskFailed then Result := 1 else Result := 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Service, Folder, Existing: Variant;
begin
  if CurUninstallStep <> usUninstall then Exit;
  Service := TaskService;
  Folder := Service.GetFolder('\');
  if FindTask(Folder, Existing) then
    if OwnedTask(Existing, False) then
      Folder.DeleteTask(TaskName, 0);
end;
