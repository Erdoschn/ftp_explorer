#define MyAppName "FTP Explorer"
#ifndef AppVersion
  #define AppVersion "0.3.21"
#endif
[Setup]
AppId={{B62C8F6D-9E15-4D7B-9A6E-3F0F4D7B2A81}
AppName={#MyAppName}
AppVersion={#AppVersion}
AppPublisher=FTP Explorer contributors
DefaultDirName={localappdata}\Programs\FTP Explorer
DefaultGroupName=FTP Explorer
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=FTPExplorer-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\\assets\\app_icon.ico
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\FTPExplorer.exe
UninstallFilesDir={app}\uninstall
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked
[Files]
Source: "..\dist\FTPExplorer.exe"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{autoprograms}\FTP Explorer"; Filename: "{app}\FTPExplorer.exe"
Name: "{autodesktop}\FTP Explorer"; Filename: "{app}\FTPExplorer.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\FTPExplorer.exe"; Description: "Launch FTP Explorer"; Flags: postinstall nowait skipifsilent
