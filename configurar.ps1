# Configura a GPU remota (endereço e token) e, no primeiro uso da versão portátil, o OBS.
#   configurar.ps1          GPU remota e cenas do OBS (primeiro uso)
#   configurar.ps1 -SoGpu   só a GPU remota (atalho "Configurar GPU remota", quando o endereço muda)
param([switch]$SoGpu)
Set-Location -Path $PSScriptRoot
$py = Join-Path $PSScriptRoot "python\python.exe"
if (-not (Test-Path $py)) { $py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe" }
$env:PYTHONUTF8 = "1"
$arq = Join-Path $PSScriptRoot "config.local.json"

# mantém o que já estiver no config.local.json; troca só o endereço e o token
$cfg = [ordered]@{}
if (Test-Path $arq) {
    try {
        $obj = Get-Content $arq -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($p in $obj.PSObject.Properties) { $cfg[$p.Name] = $p.Value }
    } catch { }
}
$atual = $cfg["whisper_remoto"]
Write-Host "Reconhecimento de voz na GPU de outra pessoa." -ForegroundColor Cyan
Write-Host "Cole o endereço (https://...trycloudflare.com) e o token que mandaram para você."
Write-Host "Deixe o endereço em branco para usar o processador deste computador."
if ($atual) { Write-Host "Endereço atual: $atual" }
$url = (Read-Host "Endereço").Trim()
$tok = ""
# aceita o endereço colado com aspas, vírgula ou dentro do JSON inteiro: fica só o https://...
if ($url -match 'https?://[^\s"'',]+') { $url = $Matches[0].TrimEnd('/') } elseif ($url) {
    Write-Host "Isso não parece um endereço (precisa começar com https://). Rode de novo." -ForegroundColor Red
    Read-Host "Aperte Enter para fechar"; exit 1
}
if ($url) {
    $tok = (Read-Host "Token").Trim()
    if ($tok -match '"whisper_token"\s*:\s*"([^"]+)"') { $tok = $Matches[1] }
    $tok = $tok.Trim('"', "'", ',', ' ')
}
$cfg.Remove("whisper_remoto"); $cfg.Remove("whisper_token")
if ($url -and $tok) { $cfg["whisper_remoto"] = $url; $cfg["whisper_token"] = $tok }
[IO.File]::WriteAllText($arq, ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

if ($url -and $tok) {
    try {
        $r = Invoke-RestMethod "$($url.TrimEnd('/'))/info" -Headers @{ Authorization = "Bearer $tok" } -TimeoutSec 10
        Write-Host "GPU remota respondeu: $($r.modelo) em $($r.dispositivo)." -ForegroundColor Green
    } catch {
        Write-Host "AVISO: a GPU remota não respondeu agora ($($_.Exception.Message))." -ForegroundColor Yellow
        Write-Host "Salvei assim mesmo. Sem ela, o reconhecimento usa o processador deste computador." -ForegroundColor Yellow
    }
} else {
    Write-Host "Vai usar o processador deste computador (modelo small)." -ForegroundColor Green
}
Write-Host "Se o Auto Prompter estiver aberto, use o atalho 'Fechar o Auto Prompter' e abra de novo."

if (-not $SoGpu) {
    if (Get-Process obs64 -ErrorAction SilentlyContinue) {
        Write-Host "Feche o OBS e rode este arquivo de novo para criar as cenas." -ForegroundColor Yellow
    } else {
        & $py -I configurar_obs.py
    }
}
Read-Host "Pronto. Aperte Enter para fechar"
