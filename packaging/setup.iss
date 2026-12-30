[Setup]
AppName=BANCUT
AppVersion=0.1.1
DefaultDirName={localappdata}\Programs\BANCUT
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\out
OutputBaseFilename=BANCUT-0.1.1-Windows-x64-Setup
[Files]
Source: "..\BANCUT\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{userprograms}\BANCUT"; Filename: "{app}\BANCUT.bat"; WorkingDir: "{app}"
