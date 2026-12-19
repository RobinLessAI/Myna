; Inno-Setup-Skript für den Windows-Installer.
; Wird automatisch von GitHub Actions ausgeführt (siehe .github/workflows/build.yml).
; Installiert ohne Administratorrechte in den Benutzerordner.

#define AppName "Myna"
#define AppPublisher "Robin Weniger, Digitale Weiterbildungen"
#define AppURL "https://www.robinweniger.de"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{B1F4C7A2-5D3E-4F81-9C6B-2E7A0D4F8C13}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppCopyright=© Robin Weniger, Digitale Weiterbildungen
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename={#AppName}-{#AppVersion}-Windows-Setup
SetupIconFile=..\..\build\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Läuft Myna noch, wird es vor dem Update geschlossen
CloseApplications=yes

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Verknüpfung auf dem Desktop erstellen"; GroupDescription: "Zusätzliche Verknüpfungen:"

[InstallDelete]
; Bei einem Update alte Programmdateien entfernen, damit keine veralteten Bibliotheken liegen bleiben
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "{#AppName} jetzt starten"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Die heruntergeladenen Modelle (mehrere GB) werden bei der Deinstallation mit entfernt.
; Aufnahmen und eigene Vorlagen in "Dokumente\Myna" bleiben erhalten.
Type: filesandordirs; Name: "{localappdata}\Robin Weniger\{#AppName}\modelle"
