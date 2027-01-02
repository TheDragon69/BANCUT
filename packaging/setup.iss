[Setup]
AppName=BANCUT
AppVersion=0.7.0
DefaultDirName={localappdata}\Programs\BANCUT
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\out
OutputBaseFilename=BANCUT-0.7.0-Windows-x64-Setup
SetupIconFile=..\scripts\bancut.ico
UninstallDisplayIcon={app}\BANCUT.exe
[InstallDelete]
Type: files; Name: "{app}\BANCUT.bat"
[Files]
Source: "..\BANCUT\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{userprograms}\BANCUT"; Filename: "{app}\BANCUT.exe"; WorkingDir: "{app}"
