; Makes Keepers-Setup.exe from the folder that pack.py gathered. usage: ISCC /DPack=folder /DVersion=1.0.0 keepers.iss
[Setup]
AppId={{7C0B6E52-3C0E-4B7A-9C57-2F1E6D1B8A40}
AppName=Keepers
AppVersion={#Version}
AppVerName=Keepers {#Version}
AppPublisher=Keepers
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\Keepers
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName=Keepers
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=Keepers-Setup
SetupIconFile=..\..\cull\app\icon.ico
UninstallDisplayIcon={app}\Keepers.ico
UninstallDisplayName=Keepers
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; The room for the models and libraries that are downloaded the first time
ExtraDiskSpaceRequired=13000000000
; If something of an open Keepers is still left, Windows ends it before the files are replaced
CloseApplications=force
RestartApplications=no
UsePreviousAppDir=yes

[Tasks]
Name: desktop; Description: "Create a desktop shortcut"

[InstallDelete]
; An update brings the whole program again. Models, libraries, scans and decisions are in other folders and stay.
Type: filesandordirs; Name: "{app}\program"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\cache"
; In "updates" are also the libraries of a version that came as an update: what is still needed of it stays, and Keepers removes the rest
Type: files; Name: "{app}\updates\state.json"

[Files]
Source: "{#Pack}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\cull\app\icon.ico"; DestDir: "{app}"; DestName: "Keepers.ico"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Keepers"; Filename: "{app}\python\pythonw.exe"; Parameters: "-X utf8 ""{app}\program\cull\app\start.py"""; WorkingDir: "{app}"; IconFilename: "{app}\Keepers.ico"; Comment: "Choose the best photos of every scene"
Name: "{autodesktop}\Keepers"; Filename: "{app}\python\pythonw.exe"; Parameters: "-X utf8 ""{app}\program\cull\app\start.py"""; WorkingDir: "{app}"; IconFilename: "{app}\Keepers.ico"; Comment: "Choose the best photos of every scene"; Tasks: desktop

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-X utf8 ""{app}\program\cull\app\start.py"""; WorkingDir: "{app}"; Description: "Open Keepers and download its AI models"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\updates"
Type: filesandordirs; Name: "{app}\program"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\libraries"
Type: filesandordirs; Name: "{app}\libraries.new"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\downloads"
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\yolo_config"
Type: filesandordirs; Name: "{commonappdata}\Keepers"
Type: files; Name: "{app}\ready.json"
Type: files; Name: "{app}\app.log"

[Code]
{ An open Keepers is closed before its files are replaced or removed; it has no window of its own that could be closed. }
procedure CloseKeepers(Folder: String);
var
  Code: Integer;
begin
  Exec(Folder + '\python\pythonw.exe', '-X utf8 "' + Folder + '\program\cull\app\start.py" --close', Folder, SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  if FileExists(ExpandConstant('{app}\program\cull\app\start.py')) then
    CloseKeepers(ExpandConstant('{app}'));
  Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (Length(WizardDirValue) > 90) then
  begin
    MsgBox('The path of this folder is too long for some of the libraries. Choose a shorter one, such as C:\Keepers.', mbError, MB_OK);
    Result := False;
  end;
end;

{ Scans and decisions are the user's work, so they are removed only when the user says so. The photos themselves are never in this folder. }
procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    CloseKeepers(ExpandConstant('{app}'));
  if (Step = usPostUninstall) and DirExists(ExpandConstant('{app}\collections')) then
    if SuppressibleMsgBox('Do you also want to delete your scans and decisions in Keepers?' + #13#10#13#10 + 'Your photos are not affected. If you choose No, the scans are kept in' + #13#10 + ExpandConstant('{app}\collections'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    begin
      DelTree(ExpandConstant('{app}\collections'), True, True, True);
      DeleteFile(ExpandConstant('{app}\settings.json'));
      RemoveDir(ExpandConstant('{app}'));
    end;
end;
