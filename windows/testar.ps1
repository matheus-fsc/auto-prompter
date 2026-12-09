# Teste de fumaça do instalador: instala em silêncio, confere arquivos, OBS, atalhos e serviços,
# transcreve sem internet com o modelo embutido e desinstala. Roda no GitHub Actions.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$falhas = @()
function Confere($ok, $msg) {
    if ($ok) { Write-Host "  ok    $msg" } else { Write-Host "  FALHA $msg" -ForegroundColor Red; $script:falhas += $msg }
}

Write-Host "== instalação silenciosa"
$setup = Resolve-Path "dist\AutoPrompter-Setup.exe"
# token falso: a GPU remota não responde no runner, então o voz.py tem de cair para a CPU
$p = Start-Process $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/GPU=http://127.0.0.1:8770", "/TOKEN=token-de-teste", "/LOG=dist\instalacao.log" -Wait -PassThru
Confere ($p.ExitCode -eq 0) "instalador terminou com código $($p.ExitCode)"
$app = Join-Path $env:LOCALAPPDATA "Programs\AutoPrompter"
$py = "$app\python\python.exe"
foreach ($f in "python\python.exe", "python\pythonw.exe", "ffmpeg\bin\ffmpeg.exe", "ffmpeg\bin\ffprobe.exe",
               "modelos\small\model.bin", "config.local.json", "unins000.exe") {
    Confere (Test-Path "$app\$f") "arquivo $f"
}
$temDados = Test-Path "$app\pacote.json"
if ($temDados) { foreach ($f in "dados\roteiro.json", "dados\slides\s-01.png") { Confere (Test-Path "$app\$f") "arquivo $f" } }
Write-Host "  config.local.json: $(Get-Content "$app\config.local.json" -Raw)"
Confere (Test-Path "$env:ProgramFiles\obs-studio\bin\64bit\obs64.exe") "OBS instalado"
Confere (-not (Test-Path "$env:ProgramFiles\Tailscale")) "Tailscale não instalada por padrão (opcional)"
$menu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Auto Prompter"
foreach ($l in "Auto Prompter", "Importar roteiro", "Exportar vídeo", "Configurar GPU remota", "Fechar o Auto Prompter", "Desinstalar") {
    Confere (Test-Path "$menu\$l.lnk") "atalho $l"
}
Confere (Test-Path "$([Environment]::GetFolderPath('Desktop'))\Auto Prompter.lnk") "atalho na área de trabalho"
$cena = Join-Path $env:APPDATA "obs-studio\basic\scenes\AutoPrompter.json"
Confere (Test-Path $cena) "coleção de cenas do OBS"
if (Test-Path $cena) {
    $c = Get-Content $cena -Raw -Encoding UTF8 | ConvertFrom-Json
    Confere ($c.current_scene -eq "Slides") "cena padrão Slides ($($c.current_scene))"
}
$perfil = Join-Path $env:APPDATA "obs-studio\basic\profiles\AutoPrompter\basic.ini"
Confere ((Test-Path $perfil) -and ((Get-Content $perfil -Raw) -match "FilePath=.*AutoPrompter")) "perfil do OBS grava em Videos\AutoPrompter"
Confere (Test-Path (Join-Path $env:APPDATA "obs-studio\plugin_config\obs-websocket\config.json")) "obs-websocket ligado"

Write-Host "== Python embutido"
Push-Location $app
$env:PYTHONUTF8 = "1"
& $py -c "import faster_whisper, ctranslate2, sounddevice, numpy, av; print('  libs ok', ctranslate2.__version__)"
Confere ($LASTEXITCODE -eq 0) "libs importam"
& $py -m py_compile config.py iniciar.py servidor.py voz.py transcricao.py configurar_obs.py preparar.py build.py editar.py cortar.py limites.py
Confere ($LASTEXITCODE -eq 0) "py_compile"
$w = & $py -c "import config, shutil; print(shutil.which('ffmpeg'))"
Confere ($w -like "*AutoPrompter\ffmpeg\bin\ffmpeg*") "ffmpeg embutido no PATH ($w)"

Write-Host "== modelo embutido sem internet"
$env:HF_HUB_OFFLINE = "1"
& $py -c "import numpy, transcricao; tr = transcricao.criar(); print('  ', tr.descricao); print('  texto:', repr(tr.stream(numpy.zeros(32000, dtype='float32'), '')))"
Confere ($LASTEXITCODE -eq 0) "transcrição local offline (com GPU remota fora do ar)"

Write-Host "== serviços (sem OBS e sem navegador)"
& $py iniciar.py --so-servicos
Start-Sleep 12
& $py iniciar.py --status
$e = (Invoke-WebRequest http://127.0.0.1:8765/estado -UseBasicParsing).StatusCode
Confere ($e -eq 200) "servidor responde /estado"
if ($temDados) {
    $s = (Invoke-WebRequest http://127.0.0.1:8765/dados/slides/s-01.png -UseBasicParsing).StatusCode
    Confere ($s -eq 200) "slide servido"
}
Write-Host "  --- voz.log"; Get-Content .run\voz.log -ErrorAction SilentlyContinue | ForEach-Object { "  $_" }
$vl = Get-Content .run\voz.log -Raw -ErrorAction SilentlyContinue
Confere ($vl -match "modelos.small \(cpu, local\) carregado") "voz.py carregou o modelo embutido"
& $py iniciar.py --parar

Write-Host "== exportar (pedaços falsos)"
$vid = Join-Path $env:USERPROFILE "Videos\AutoPrompter\trechos"
New-Item -ItemType Directory -Force $vid | Out-Null
foreach ($n in "01", "02") {
    & "$app\ffmpeg\bin\ffmpeg.exe" -v error -y -f lavfi -i "color=c=blue:s=1920x1080:r=30:d=3" -f lavfi -i "sine=f=440:d=3" -c:v libx264 -c:a aac -shortest "$vid\slide-$n`_p01.mp4"
}
'{"slide-01_p01.mp4": {"w0": 0, "w1": 5, "dur": 3}, "slide-02_p01.mp4": {"w0": 6, "w1": 9, "dur": 3}}' | Set-Content "$vid\pecas.json" -Encoding ascii
& $py editar.py
Confere ($LASTEXITCODE -eq 0) "editar.py exportou"
Get-ChildItem (Split-Path $vid) -Filter *.mp4 | ForEach-Object { "  $($_.Name) $([math]::Round($_.Length / 1KB)) KB" }
Write-Host "== pacote de partes: exportar, enviar para a GPU remota e importar"
$exp = (& $py pacote.py exportar) -join "`n" | ConvertFrom-Json
Confere ($exp.ok -and (Test-Path $exp.arquivo)) "pacote.py exportar ($($exp.pedacos) pedaços, $($exp.mb) MB)"
# servidor de GPU local (modelo small embutido) no papel de quem empresta a GPU
$gpu = Start-Process $py -ArgumentList "servidor_gpu.py" -WorkingDirectory $app -PassThru -WindowStyle Hidden `
       -RedirectStandardOutput "$env:TEMP\gpu.out" -RedirectStandardError "$env:TEMP\gpu.err"
$tok = $null
foreach ($k in 1..60) {
    Start-Sleep 1
    if (Test-Path "$app\.run\gpu_token") { $tok = (Get-Content "$app\.run\gpu_token" -Raw).Trim() }
    try { if ($tok) { Invoke-RestMethod http://127.0.0.1:8770/info -Headers @{ Authorization = "Bearer $tok" } | Out-Null; break } } catch { }
}
Confere ($tok) "servidor_gpu.py subiu e gerou o token"
$cfgTeste = "$env:TEMP\cfg-envio.json"
"{`"whisper_remoto`": `"http://127.0.0.1:8770`", `"whisper_token`": `"$tok`"}" | Set-Content $cfgTeste -Encoding ascii
$env:AUTOPROMPTER_CONFIG = $cfgTeste
$env:HF_HUB_OFFLINE = $null
$env:PACOTE = (Get-Item $exp.arquivo).FullName
$env_out = & $py -c "import os, json, pacote; print(json.dumps(pacote.enviar(os.environ['PACOTE'])))"
Write-Host "  enviar: $env_out"
$env_r = $env_out | ConvertFrom-Json
$receb = Join-Path $env:USERPROFILE "Videos\AutoPrompter\recebidos\$((Get-Item $exp.arquivo).Name)"
Confere ($env_r.ok -and (Test-Path $receb)) "pacote.py enviar chegou em recebidos"
Remove-Item Env:AUTOPROMPTER_CONFIG
Stop-Process -Id $gpu.Id -Force -ErrorAction SilentlyContinue
Remove-Item "$vid\slide-*_p*.mp4"
$imp = (& $py pacote.py importar $receb) -join "`n" | ConvertFrom-Json
Confere ($imp.ok -and (Test-Path "$vid\slide-01_p01.mp4") -and (Test-Path "$vid\slide-02_p01.mp4")) "pacote.py importar ($($imp.pedacos) pedaços)"
& $py iniciar.py --so-servicos | Out-Null
Start-Sleep 3
$lista = Invoke-RestMethod http://127.0.0.1:8765/pacote/lista
Confere ($lista.pacotes.Count -ge 2) "rota /pacote/lista ($($lista.pacotes.Count) pacotes)"
& $py iniciar.py --parar | Out-Null

Write-Host "== sintaxe dos scripts PowerShell"
foreach ($f in Get-ChildItem $app -Filter *.ps1) {
    $erros = $null
    [System.Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$null, [ref]$erros) | Out-Null
    Confere ($erros.Count -eq 0) "$($f.Name) sem erro de sintaxe"
}
Pop-Location

Write-Host "== desinstalação"
$p = Start-Process "$app\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait -PassThru
Start-Sleep 5
Confere (-not (Test-Path "$app\python")) "desinstalador removeu o programa"
Confere (-not (Test-Path "$menu\Auto Prompter.lnk")) "desinstalador removeu os atalhos"

if ($falhas.Count) { Write-Host "`n$($falhas.Count) falha(s): $($falhas -join '; ')" -ForegroundColor Red; exit 1 }
Write-Host "`ntudo ok" -ForegroundColor Green
