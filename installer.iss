[Setup]
AppId=SystemMonitorLaimaster123
AppName=System Monitor
AppVersion={#AppVersion}
DefaultDirName={autopf}\System Monitor
DefaultGroupName=System Monitor
UsePreviousAppDir=no
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\SystemMonitor.exe

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#AppFiles}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\System Monitor"; Filename: "{app}\SystemMonitor.exe"; WorkingDir: "{app}"
