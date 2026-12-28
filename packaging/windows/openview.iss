; OpenView's installer for Windows (Inno Setup 6). build.py calls it with /DVersion and /DFrom.
#ifndef Version
  #error Run packaging/windows/build.py
#endif

[Setup]
AppId={{7E0B6B0E-5E0C-4C55-9E7C-0F1D3B1B9A21}
AppName=OpenView
AppVersion={#Version}
AppPublisher=MFaiqKhan
AppPublisherURL=https://github.com/MFaiqKhan/OpenView
AppSupportURL=https://github.com/MFaiqKhan/OpenView/issues
DefaultDirName={localappdata}\Programs\OpenView
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=OpenView-Setup
SetupIconFile=..\..\tandem\icons\openview.ico
UninstallDisplayIcon={app}\python\Lib\site-packages\tandem\icons\openview.ico
UninstallDisplayName=OpenView
LicenseFile=..\..\LICENSE
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=no

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"; Flags: unchecked

[InstallDelete]
; an update must not leave parts of the old version between the new ones
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#From}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\OpenView"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m tandem.cli app"; WorkingDir: "{app}"; IconFilename: "{app}\python\Lib\site-packages\tandem\icons\openview.ico"; AppUserModelID: "MFaiqKhan.OpenView"; Comment: "Say ""OpenView, ..."" and it does it on your computer"
Name: "{autoprograms}\OpenView settings"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m tandem.cli settings"; WorkingDir: "{app}"; IconFilename: "{app}\python\Lib\site-packages\tandem\icons\openview.ico"
Name: "{autodesktop}\OpenView"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m tandem.cli app"; WorkingDir: "{app}"; IconFilename: "{app}\python\Lib\site-packages\tandem\icons\openview.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m tandem.cli app"; WorkingDir: "{app}"; Description: "Start OpenView"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: "-m tandem.cli quit"; Flags: runhidden; RunOnceId: "quit"

[UninstallDelete]
; what Python wrote beside the program. Settings, keys and undo copies in the user's own folders stay
Type: filesandordirs; Name: "{app}\python"

[Registry]
; "Start when I sign in" is written by OpenView itself; the uninstaller takes it away
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "OpenView"; Flags: uninsdeletevalue dontcreatekey

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { an older OpenView that runs is closed first, in order: its files are in use }
  if FileExists(ExpandConstant('{app}\python\python.exe')) then
    Exec(ExpandConstant('{app}\python\python.exe'), '-m tandem.cli quit', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
