#ifndef AppVersion
  #error AppVersion must be passed with /DAppVersion=x.y.z
#endif

[Setup]
AppId={{B6F1C3A2-5D7E-4C8B-9A41-2E0F6D3B7C95}
AppName=ProShow PDF
AppVersion={#AppVersion}
AppPublisher=Professional Show
DefaultDirName={autopf}\ProShowPDF
DefaultGroupName=ProShow PDF
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=ProShowPDF-Setup
SetupIconFile=..\proshowpdf\resources\ProShowPDF.ico
UninstallDisplayIcon={app}\ProShowPDF.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\ProShowPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ProShow PDF"; Filename: "{app}\ProShowPDF.exe"
Name: "{autodesktop}\ProShow PDF"; Filename: "{app}\ProShowPDF.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ProShowPDF.exe"; Description: "{cm:LaunchProgram,ProShow PDF}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\ProShowPDF.exe"; Flags: nowait runasoriginaluser; Check: ShouldRelaunch

[Code]
{ The in-app updater runs this setup with /relaunch=1 and expects the app back. }
function ShouldRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
