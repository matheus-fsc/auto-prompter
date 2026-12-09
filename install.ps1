# Instalador do Auto Prompter no Windows 10/11.
#
#   instalar.bat            (ou: powershell -ExecutionPolicy Bypass -File install.ps1)
#   instalar.bat -Y         não pergunta nada
#   instalar.bat -SemSistema pula o winget (Python, OBS, ffmpeg e Tailscale já instalados)
#
# O que faz:
#   1. instala pelo winget o que faltar: Python 3.12, OBS Studio, ffmpeg e Tailscale
#   2. cria o .venv com faster-whisper, numpy e sounddevice (e CUDA, se houver GPU NVIDIA)
#   3. pergunta o endereço e o token da GPU remota (ou baixa o modelo small para usar a CPU)
#   4. cria no OBS o perfil e as cenas do Auto Prompter (com backup da configuração atual)
param([switch]$Y, [switch]$SemSistema)
# "Continue": no PowerShell 5.1, avisos no stderr de programas (pip, winget) viram exceção com "Stop".
# Os erros são conferidos pelo $LASTEXITCODE.
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

function Passo($t) { Write-Host ""; Write-Host "==> $t" -ForegroundColor Cyan }
function Aviso($t) { Write-Host "    AVISO: $t" -ForegroundColor Yellow }
function Tem($c) { return [bool](Get-Command $c -ErrorAction SilentlyContinue) }
function Pergunta($t) {
    if ($Y) { return $true }
    $r = Read-Host "$t [S/n]"
    return ($r -eq "" -or $r -match "^[sSyY]")
}
function AtualizaPath {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}
function AchaPython {
    # o launcher "py" escolhe a versão; o python da Microsoft Store não serve para venv
    if (Tem "py") {
        foreach ($v in "3.12", "3.11", "3.10") {
            & py "-$v" -c "import sys" 2>$null
            if ($LASTEXITCODE -eq 0) { return ,@("py", "-$v") }
        }
    }
    foreach ($v in "312", "311", "310") {
        $p = Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe"
        if (Test-Path $p) { return ,@($p) }
    }
    return $null
}

# 1. programas -----------------------------------------------------------------------
if (-not $SemSistema) {
    Passo "Programas do sistema (winget)"
    if (-not (Tem "winget")) {
        Aviso "winget não encontrado. Instale à mão: Python 3.12, OBS Studio, ffmpeg e Tailscale, e rode com -SemSistema."
    } else {
        $obsExe = Join-Path $env:ProgramFiles "obs-studio\bin\64bit\obs64.exe"
        $faltam = @()
        if (-not (AchaPython)) { $faltam += ,@("Python 3.12", "Python.Python.3.12") }
        if (-not (Test-Path $obsExe)) { $faltam += ,@("OBS Studio", "OBSProject.OBSStudio") }
        if (-not (Tem "ffmpeg")) { $faltam += ,@("ffmpeg", "Gyan.FFmpeg") }
        if (-not (Tem "tailscale") -and -not (Test-Path (Join-Path $env:ProgramFiles "Tailscale\tailscale.exe"))) {
            $faltam += ,@("Tailscale", "Tailscale.Tailscale")
        }
        if ($faltam.Count -eq 0) {
            Write-Host "    tudo instalado"
        } else {
            Write-Host ("    faltam: " + (($faltam | ForEach-Object { $_[0] }) -join ", "))
            if (Pergunta "    Instalar pelo winget?") {
                foreach ($f in $faltam) {
                    Write-Host "    instalando $($f[0])..."
                    winget install -e --id $f[1] --accept-source-agreements --accept-package-agreements --silent
                }
                AtualizaPath
            }
        }
    }
}

# 2. venv ------------------------------------------------------------------------------
Passo "Ambiente Python do reconhecimento de voz (.venv)"
$py = AchaPython
if (-not $py) {
    Write-Host "    Python 3.10 a 3.12 não encontrado. Instale o Python 3.12 (python.org ou winget) e rode de novo." -ForegroundColor Red
    exit 1
}
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    $cmd = $py[0]; $args0 = @($py | Select-Object -Skip 1)
    & $cmd @args0 -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host "    falha ao criar o .venv" -ForegroundColor Red; exit 1 }
}
& $venvPy -m pip install -q --upgrade pip
& $venvPy -m pip install -q -r requirements-windows.txt
if ($LASTEXITCODE -ne 0) { Write-Host "    falha no pip install" -ForegroundColor Red; exit 1 }
$temNvidia = (Tem "nvidia-smi")
if ($temNvidia) {
    Passo "GPU NVIDIA encontrada: instalando bibliotecas CUDA no .venv"
    & $venvPy -m pip install -q -r requirements-gpu.txt
}

# 3. GPU remota ou modelo local -----------------------------------------------------------
Passo "Reconhecimento de voz"
$cfgFile = Join-Path $PSScriptRoot "config.local.json"
$cfg = @{}
if (Test-Path $cfgFile) {
    $obj = Get-Content $cfgFile -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($p in $obj.PSObject.Properties) { $cfg[$p.Name] = $p.Value }
}
if (-not $cfg.ContainsKey("whisper_remoto") -and -not $Y) {
    Write-Host "    Se um amigo vai emprestar a GPU pela Tailscale, cole o endereço e o token que ele mandou."
    Write-Host "    (aparecem na página de controle dele, em 'Para a outra pessoa usar'). Enter pula."
    $url = Read-Host "    endereço (ex.: http://100.x.y.z:8770)"
    if ($url) {
        $tok = Read-Host "    token"
        $cfg["whisper_remoto"] = $url.Trim()
        $cfg["whisper_token"] = $tok.Trim()
    }
}
if ($cfg.Count -gt 0) {
    $json = $cfg | ConvertTo-Json
    [IO.File]::WriteAllText($cfgFile, $json, (New-Object Text.UTF8Encoding $false))
    Write-Host "    config.local.json salvo"
}
if ($cfg.ContainsKey("whisper_remoto")) {
    Write-Host "    usando a GPU remota $($cfg['whisper_remoto']) (a Tailscale precisa estar conectada)"
} else {
    Write-Host "    sem GPU remota: baixando o modelo para rodar aqui (pode levar alguns minutos)"
    $env:PYTHONUTF8 = "1"
    & $venvPy -c "import config; from faster_whisper import WhisperModel; n, d, t = config.modelo(); WhisperModel(n, device='cpu', compute_type='int8'); print('    modelo', n, 'pronto')"
}

# 4. OBS ---------------------------------------------------------------------------------
Passo "OBS"
$obsRodando = [bool](Get-Process obs64 -ErrorAction SilentlyContinue)
if ($obsRodando) {
    Aviso "feche o OBS e rode: .venv\Scripts\python.exe configurar_obs.py"
} elseif (Pergunta "    Criar no OBS o perfil e as cenas do Auto Prompter (faz backup antes)?") {
    $env:PYTHONUTF8 = "1"
    & $venvPy -I configurar_obs.py
}

Passo "Pronto"
Write-Host @"
    1. Escreva o roteiro (veja exemplos\roteiro-exemplo.md) e importe:
           preparar.bat texto meu-roteiro.md
    2. Abra tudo:
           iniciar.bat
    Veja LEIA-WINDOWS.md para os detalhes.
"@
