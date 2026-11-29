[Setup]
AppId={{F9A3EBCB-17F0-4E8B-A51C-226482776930}
AppName=Job Hunter
AppVersion={#AppVersion}
AppPublisher=Job Hunter
AppPublisherURL=https://github.com/alphaomegacorporate/job-hunter
DefaultDirName={localappdata}\Programs\Job Hunter
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\JobHunter.exe
OutputBaseFilename=job-hunter-{#AppVersion}-windows-x64-setup
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Job Hunter"; Filename: "{app}\JobHunter.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\JobHunter.exe"; Description: "{cm:LaunchProgram,Job Hunter}"; Flags: postinstall nowait skipifsilent
