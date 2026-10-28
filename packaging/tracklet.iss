; Установщик Tracklet (Inno Setup 6). Собирается после PyInstaller, см. packaging/build.ps1.
; Ставится в профиль пользователя без прав администратора.

#define AppVersion "1.0.0"

[Setup]
AppId={{057D88C8-DCC7-4D81-A6C0-66389580356D}
AppName=Tracklet
AppVersion={#AppVersion}
AppPublisher=Tracklet
DefaultDirName={localappdata}\Programs\Tracklet
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=TrackletSetup-{#AppVersion}
SetupIconFile=..\build\tracklet.ico
UninstallDisplayIcon={app}\Tracklet.exe
UninstallDisplayName=Tracklet
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; при обновлении работающая программа закрывается (иначе её файлы нельзя заменить)
CloseApplications=force
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "autostart"; Description: "Запускать Tracklet вместе с Windows"
Name: "desktopicon"; Description: "Значок на рабочем столе"; Flags: unchecked

[Files]
Source: "..\dist\Tracklet\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Tracklet"; Filename: "{app}\Tracklet.exe"
Name: "{autodesktop}\Tracklet"; Filename: "{app}\Tracklet.exe"; Tasks: desktopicon

[Registry]
; та же запись, что делает пункт «Запускать вместе с Windows» в меню программы
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Tracklet"; ValueData: """{app}\Tracklet.exe"""; Tasks: autostart

[Run]
Filename: "{app}\Tracklet.exe"; Description: "Запустить Tracklet"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im Tracklet.exe"; Flags: runhidden; RunOnceId: "StopTracklet"
; автозапуск мог быть включён и из меню программы, поэтому запись удаляется в любом случае
Filename: "{sys}\reg.exe"; Parameters: "delete HKCU\Software\Microsoft\Windows\CurrentVersion\Run /v Tracklet /f"; Flags: runhidden; RunOnceId: "RemoveAutostart"

; Данные пользователя (%LOCALAPPDATA%\Tracklet) при удалении программы не трогаются.
