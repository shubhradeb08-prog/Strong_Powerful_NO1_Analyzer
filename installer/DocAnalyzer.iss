; Inno Setup script for the one-click Windows installer.
; Built by .github/workflows/windows-installer.yml:
;   iscc /DAppVersion=0.1.0 /DSourceDir=<staged app folder> installer\DocAnalyzer.iss
; The staged folder holds the Flutter app (doc_analyzer.exe and its files) and a
; "service" sub-folder with the packaged analysis service and its OCR models.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\stage"
#endif

[Setup]
AppId={{6E0C3C1B-7F7B-4C1E-9C8A-3D2B7C9A41D5}
AppName=Document Analyzer
AppVersion={#AppVersion}
AppPublisher=Document Analyzer
DefaultDirName={autopf}\DocAnalyzer
DefaultGroupName=Document Analyzer
DisableProgramGroupPage=yes
; Installs for the current user only: no administrator password needed.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=DocAnalyzer-Setup
SetupIconFile=..\windows\runner\resources\app_icon.ico
UninstallDisplayIcon={app}\doc_analyzer.exe
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Document Analyzer"; Filename: "{app}\doc_analyzer.exe"
Name: "{group}\Uninstall Document Analyzer"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Document Analyzer"; Filename: "{app}\doc_analyzer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\doc_analyzer.exe"; Description: "Open Document Analyzer now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Stop the analysis service if it is still running, so its files can be removed.
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM doc_analyzer_service.exe"; Flags: runhidden; RunOnceId: "StopService"

[Code]
// Stop a running service before files are replaced during an update.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM doc_analyzer_service.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
