; Daedalus installer (Inno Setup 6). Built by packaging\build_windows.ps1:
;   ISCC /DAppVersion=3.0.44 /DSource=build\Daedalus /Obuild\out packaging\daedalus.iss
; Per-user by default (no admin, and the in-app updater can write the files); "Install for all users" is offered.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Source
  #define Source "..\build\Daedalus"
#endif

[Setup]
AppId={{6B0E8F5C-3A1D-4C57-9E2B-D4E1A7C0B9F2}
AppName=Daedalus
AppVersion={#AppVersion}
AppVerName=Daedalus {#AppVersion}
AppPublisher=Ankur Narula
AppPublisherURL=https://github.com/ayenn1214/daedalus
AppSupportURL=https://github.com/ayenn1214/daedalus/issues
AppUpdatesURL=https://github.com/ayenn1214/daedalus/releases
DefaultDirName={autopf}\Daedalus
DefaultGroupName=Daedalus
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
SetupIconFile=daedalus.ico
UninstallDisplayIcon={app}\Daedalus.exe
UninstallDisplayName=Daedalus
OutputBaseFilename=DaedalusSetup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}
VersionInfoProductName=Daedalus
VersionInfoDescription=Daedalus setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "extraicons"; Description: "Start-menu shortcuts for DIMS, Drawings and CAD Link (SolidWorks)"; GroupDescription: "Shortcuts:"
Name: "fileassoc"; Description: "Open .daedalus files with Daedalus"; GroupDescription: "Files:"
Name: "icarus"; Description: "Set up Icarus's local AI now (Ollama + a model, several GB download)"; GroupDescription: "Icarus:"; Flags: unchecked

[InstallDelete]
; a clean code folder (modules deleted upstream don't linger); the Python runtime is updated in place
Type: filesandordirs; Name: "{app}\daedalus"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Daedalus"; Filename: "{app}\Daedalus.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\Daedalus tools\Daedalus DIMS (inventory)"; Filename: "{app}\Daedalus.exe"; Parameters: "--only inventory"; WorkingDir: "{app}"; Tasks: extraicons
Name: "{autoprograms}\Daedalus tools\Daedalus Drawings"; Filename: "{app}\Daedalus.exe"; Parameters: "--only drawing"; WorkingDir: "{app}"; Tasks: extraicons
Name: "{autoprograms}\Daedalus tools\Daedalus CAD Link (SolidWorks)"; Filename: "{app}\Daedalus.exe"; Parameters: "--sw"; WorkingDir: "{app}"; Tasks: extraicons
Name: "{autoprograms}\Daedalus tools\Daedalus setup check"; Filename: "{app}\Daedalus-cli.exe"; Parameters: "--check"; WorkingDir: "{app}"; Tasks: extraicons
Name: "{autodesktop}\Daedalus"; Filename: "{app}\Daedalus.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.daedalus"; ValueType: string; ValueName: ""; ValueData: "Daedalus.Part"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\Daedalus.Part"; ValueType: string; ValueName: ""; ValueData: "Daedalus part"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\Daedalus.Part\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Daedalus.exe,0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\Daedalus.Part\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Daedalus.exe"" ""%1"""; Tasks: fileassoc

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\install.ps1"" -AgentOnly -NoShortcut"; StatusMsg: "Setting up Icarus (Ollama + model)…"; Tasks: icarus; Flags: waituntilterminated
Filename: "{app}\Daedalus.exe"; Description: "Start Daedalus"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; files the app writes itself (pip upgrades, update backups, compiled caches) — your parts, settings and DIMS data
; live elsewhere and stay
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\daedalus"
Type: filesandordirs; Name: "{app}\.update"
