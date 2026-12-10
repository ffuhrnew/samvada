; What: Inno Setup recipe for "samvada-core-<version>-windows-x64-setup.exe".
; Why:  the Windows way to install a program: a setup that copies the files and puts `samvada` on the PATH.
; How:  per-user install (no administrator needed) into %LOCALAPPDATA%\Programs\samvada-core; the PATH entry is the
;       user's own. Version comes in with /DAppVersion=... ; run from the repo root after pyinstaller.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppName=samvada core
AppVersion={#AppVersion}
AppPublisher=Friedrich Fuhr
AppPublisherURL=https://github.com/ffuhrnew/samvada
DefaultDirName={autopf}\samvada-core
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\..\dist-pkg
OutputBaseFilename=samvada-core-{#AppVersion}-windows-x64-setup
LicenseFile=..\..\LICENSE
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
[Files]
Source: "..\..\dist\samvada\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\NOTICE"; DestDir: "{app}"; Flags: ignoreversion
[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Check: NeedsPath(ExpandConstant('{app}'))
[Code]
function NeedsPath(Dir: string): Boolean;
var Path: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Path) then begin Result := True; exit; end;
  Result := Pos(';' + Lowercase(Dir) + ';', ';' + Lowercase(Path) + ';') = 0;
end;
