; Ember installer (Inno Setup 6). CI passes the version: ISCC /DVersion=1.2.0
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6C3E2F7A-9B41-4E58-A0D2-E3B7F1C95A20}
AppName=Ember
AppVersion={#Version}
AppVerName=Ember {#Version}
AppPublisher=Senvor
AppPublisherURL=https://github.com/Senvor/Ember
AppSupportURL=https://github.com/Senvor/Ember/issues
AppUpdatesURL=https://github.com/Senvor/Ember/releases
; Per user, no admin prompt. This also lets Ember update itself.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Ember
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableReadyPage=yes
UninstallDisplayIcon={app}\Ember.exe
UninstallDisplayName=Ember
SetupIconFile=..\assets\logo.ico
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no
OutputDir=..\out
OutputBaseFilename=Ember-Setup-x64

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Ember\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Old files from a previous version (PyInstaller renames things between builds)
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
; AppUserModelID matches the one Ember sets at runtime (ui.APP_ID), so the taskbar
; shows the shortcut's crisp icon and a pinned Ember groups with the running window.
Name: "{autoprograms}\Ember"; Filename: "{app}\Ember.exe"; IconFilename: "{app}\Ember.exe"; AppUserModelID: "Senvor.Ember"
Name: "{autodesktop}\Ember"; Filename: "{app}\Ember.exe"; IconFilename: "{app}\Ember.exe"; AppUserModelID: "Senvor.Ember"; Tasks: desktopicon

[Run]
Filename: "{app}\Ember.exe"; Description: "Start Ember"; Flags: nowait postinstall skipifsilent

; Your settings, playlists and downloads live in AppData and are kept on uninstall.
