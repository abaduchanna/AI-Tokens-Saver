#define AppName "AI Token Saver"
#define AppVersion "1.0.1"

[Setup]
AppId={{5C0A7E21-93B4-4F6D-8E17-A2D9F4B1C650}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\AITokenSaver
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=installer
OutputBaseFilename=AITokenSaver_Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\AITokenSaver.exe
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
; Setup/Uninstall enable RedirectionGuard and child processes inherit it. uv then fails on its
; python junctions (os error 448) when the app is started by Setup or removes add-ons on uninstall.
RedirectionGuard=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\AITokenSaver\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\AITokenSaver.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\AITokenSaver.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AITokenSaver.exe"; Description: "Start AI Token Saver"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\AITokenSaver.exe"; Parameters: "--uninstall"; RunOnceId: "AtsUndoConfig"; Flags: runhidden waituntilterminated
