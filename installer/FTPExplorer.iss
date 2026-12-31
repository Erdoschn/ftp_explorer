; 安装器脚本：定义产品身份、安装位置、快捷方式、卸载信息和安装后启动行为。
#define MyAppName "FTP Explorer"
#ifndef AppVersion
  #define AppVersion "0.3.24"
#endif
; [Setup] 控制安装包身份、默认安装目录、权限级别、压缩方式和输出文件名。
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
SetupIconFile=..\assets\app_icon.ico
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\FTPExplorer.exe
UninstallFilesDir={app}\uninstall
; [Tasks] 声明可选安装任务，例如是否创建桌面快捷方式。
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked
; [Files] 指定要复制到用户安装目录的主程序文件。
[Files]
Source: "..\dist\FTPExplorer.exe"; DestDir: "{app}"; Flags: ignoreversion
; [Icons] 定义开始菜单和可选桌面快捷方式，图标默认取目标 EXE 的图标。
[Icons]
Name: "{autoprograms}\FTP Explorer"; Filename: "{app}\FTPExplorer.exe"
Name: "{autodesktop}\FTP Explorer"; Filename: "{app}\FTPExplorer.exe"; Tasks: desktopicon
; [Run] 定义安装完成后可执行的启动动作；静默安装时跳过。
[Run]
Filename: "{app}\FTPExplorer.exe"; Description: "Launch FTP Explorer"; Flags: postinstall nowait skipifsilent
