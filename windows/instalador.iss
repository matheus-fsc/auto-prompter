﻿; Instalador do Auto Prompter para Windows (Inno Setup 6).
; Compilado pelo .github/workflows/windows.yml a partir de dist\app (código, Python embutido com as
; libs, ffmpeg, modelo small, dados do roteiro) e dist\extras (instaladores do OBS e da Tailscale).
#define Versao GetEnv("AP_VERSAO")
#if Versao == ""
  #define Versao "0.0.0"
#endif

[Setup]
AppId={{8B7D3F2A-5C1E-4E9B-9A3D-2F6C1B7E4A10}
AppName=Auto Prompter
AppVersion={#Versao}
AppPublisher=Auto Prompter
AppPublisherURL=https://github.com/matheus-fsc/auto-prompter
DefaultDirName={localappdata}\Programs\AutoPrompter
DefaultGroupName=Auto Prompter
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=AutoPrompter-Setup
Compression=lzma2/fast
SolidCompression=no
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=Auto Prompter
CloseApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "obs"; Description: "Instalar o OBS Studio (grava o vídeo)"; Check: not ObsInstalado
Name: "tailscale"; Description: "Instalar a Tailscale (opcional: só se a GPU remota for pela Tailscale)"; Flags: unchecked; Check: not TailscaleInstalado
Name: "desktop"; Description: "Criar atalhos na Área de trabalho"

[Files]
Source: "..\dist\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\extras\obs-setup.exe"; DestDir: "{tmp}"; Tasks: obs
Source: "..\dist\extras\tailscale-setup.msi"; DestDir: "{tmp}"; Tasks: tailscale

[Icons]
Name: "{autoprograms}\Auto Prompter\Auto Prompter"; Filename: "{app}\python\pythonw.exe"; Parameters: "iniciar.py --janela"; WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 137
Name: "{autoprograms}\Auto Prompter\Importar roteiro"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -STA -File ""{app}\importar.ps1"""; WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 70
Name: "{autoprograms}\Auto Prompter\Configurar GPU remota"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\configurar.ps1"" -SoGpu"; WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 13
Name: "{autoprograms}\Auto Prompter\Exportar vídeo"; Filename: "{app}\exportar.bat"; WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 115
Name: "{autoprograms}\Auto Prompter\Pasta dos vídeos"; Filename: "{code:PastaVideos}"
Name: "{autoprograms}\Auto Prompter\Roteiro e slides"; Filename: "{app}\video"
Name: "{autoprograms}\Auto Prompter\Fechar o Auto Prompter"; Filename: "{app}\python\pythonw.exe"; Parameters: "iniciar.py --parar"; WorkingDir: "{app}"
Name: "{autoprograms}\Auto Prompter\Leia-me"; Filename: "{win}\notepad.exe"; Parameters: """{app}\LEIA-WINDOWS.md"""
Name: "{autoprograms}\Auto Prompter\Desinstalar"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Auto Prompter"; Filename: "{app}\python\pythonw.exe"; Parameters: "iniciar.py --janela"; WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 137; Tasks: desktop
Name: "{autodesktop}\Exportar vídeo"; Filename: "{app}\exportar.bat"; WorkingDir: "{app}"; IconFilename: "{sys}\shell32.dll"; IconIndex: 115; Tasks: desktop

[Run]
Filename: "{tmp}\obs-setup.exe"; Parameters: "/S"; Flags: shellexec waituntilterminated; Verb: "runas"; Tasks: obs; StatusMsg: "Instalando o OBS Studio..."
Filename: "msiexec.exe"; Parameters: "/i ""{tmp}\tailscale-setup.msi"" /qn /norestart"; Flags: shellexec waituntilterminated; Verb: "runas"; Tasks: tailscale; StatusMsg: "Instalando a Tailscale..."
Filename: "{app}\python\python.exe"; Parameters: "-I configurar_obs.py"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; StatusMsg: "Configurando o OBS..."; Check: not ObsRodando
Filename: "{app}\python\pythonw.exe"; Parameters: "iniciar.py --janela"; WorkingDir: "{app}"; Description: "Abrir o Auto Prompter agora"; Flags: postinstall nowait skipifsilent unchecked

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: "-I iniciar.py --parar"; WorkingDir: "{app}"; Flags: runhidden; RunOnceId: "Parar"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
var
  GpuPage: TInputQueryWizardPage;

function ObsInstalado: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\obs-studio\bin\64bit\obs64.exe'));
end;

function TailscaleInstalado: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\Tailscale\tailscale.exe')) or
            FileExists(ExpandConstant('{commonpf64}\Tailscale\tailscale-ipn.exe'));
end;

function ObsRodando: Boolean;
var
  Codigo: Integer;
begin
  Result := Exec(ExpandConstant('{cmd}'), '/C tasklist /FI "IMAGENAME eq obs64.exe" | find /I "obs64.exe"',
                 '', SW_HIDE, ewWaitUntilTerminated, Codigo) and (Codigo = 0);
end;

function PastaVideos(Param: String): String;
begin
  Result := ExpandConstant('{%USERPROFILE}\Videos\AutoPrompter');
end;

procedure InitializeWizard;
begin
  GpuPage := CreateInputQueryPage(wpSelectTasks, 'GPU remota (opcional)',
    'Reconhecimento de voz na GPU de outra pessoa',
    'Cole o endereço (https://...trycloudflare.com) e o token que mandaram para você, pelo Discord por exemplo. ' +
    'Se deixar em branco, o reconhecimento roda no processador deste computador, um pouco mais devagar. ' +
    'O endereço muda quando a outra pessoa reinicia o compartilhamento: para trocar depois, use o atalho ' +
    '"Configurar GPU remota" no Menu Iniciar.');
  GpuPage.Add('Endereço:', False);
  GpuPage.Add('Token:', False);
  GpuPage.Values[0] := ExpandConstant('{param:GPU|}');
  GpuPage.Values[1] := ExpandConstant('{param:TOKEN|}');
end;

function Limpa(S: String): String;
begin
  Result := Trim(S);
  StringChangeEx(Result, '"', '', True);
  StringChangeEx(Result, '\', '', True);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Url, Tok, Arq: String;
begin
  { grava antes de copiar os arquivos: o configurar_obs.py do [Run] já lê o config }
  if CurStep = ssInstall then
  begin
    Url := Limpa(GpuPage.Values[0]);
    Tok := Limpa(GpuPage.Values[1]);
    ForceDirectories(ExpandConstant('{app}'));
    Arq := ExpandConstant('{app}\config.local.json');
    if (Url <> '') and (Tok <> '') then
      SaveStringToFile(Arq, '{"whisper_remoto": "' + Url + '", "whisper_token": "' + Tok + '"}' + #13#10, False)
    else if not FileExists(Arq) then
      SaveStringToFile(Arq, '{}' + #13#10, False);
  end;
end;
