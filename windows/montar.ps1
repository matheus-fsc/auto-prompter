# Monta dist\app (o que vai instalado) e dist\extras (OBS e Tailscale) para o instalador e o zip portátil.
# Roda no GitHub Actions (windows-latest), com o Python 3.12 do setup-python no PATH e GH_TOKEN definido.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # o Invoke-WebRequest fica muito lento com a barra de progresso
Set-Location (Split-Path $PSScriptRoot)
$PyVer = "3.12.8"
$app = "dist\app"; $extras = "dist\extras"; $tmp = "dist\tmp"
Remove-Item -Recurse -Force dist -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $app, $extras, $tmp | Out-Null

Write-Host "== código"
git archive --format=zip -o "$tmp\codigo.zip" HEAD
Expand-Archive "$tmp\codigo.zip" $app
Remove-Item -Recurse -Force "$app\.github", "$app\windows", "$app\install.ps1", "$app\instalar.bat"

Write-Host "== Python $PyVer embutido"
Invoke-WebRequest "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip" -OutFile "$tmp\py.zip"
Expand-Archive "$tmp\py.zip" "$app\python"
# ._pth: o Python embutido só enxerga estes caminhos; ".." é a pasta do programa (config.py etc.)
Set-Content "$app\python\python312._pth" "python312.zip`r`n.`r`nLib\site-packages`r`n..`r`nimport site" -Encoding ascii
python -m pip install --no-warn-script-location --only-binary=:all: --target "$app\python\Lib\site-packages" -r requirements-windows.txt
if ($LASTEXITCODE) { throw "pip falhou" }

Write-Host "== ffmpeg"
Invoke-WebRequest "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile "$tmp\ff.zip"
Expand-Archive "$tmp\ff.zip" "$tmp\ff"
New-Item -ItemType Directory -Force "$app\ffmpeg\bin" | Out-Null
Get-ChildItem "$tmp\ff" -Recurse -Include ffmpeg.exe, ffprobe.exe | Copy-Item -Destination "$app\ffmpeg\bin"

Write-Host "== modelo small"
python -m pip install -q huggingface_hub
python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small', local_dir=r'$app\modelos\small')"
Remove-Item -Recurse -Force "$app\modelos\small\.cache" -ErrorAction SilentlyContinue

Write-Host "== dados do roteiro (opcional: release rascunho "dados do pacote")"
$id = gh api "repos/$env:GITHUB_REPOSITORY/releases" --jq '.[] | select(.name | startswith("dados do pacote")) | .assets[0].id' | Select-Object -First 1
if ($id) {
    $h = @{ Authorization = "Bearer $env:GH_TOKEN"; Accept = "application/octet-stream" }
    Invoke-WebRequest "https://api.github.com/repos/$env:GITHUB_REPOSITORY/releases/assets/$id" -Headers $h -OutFile "$tmp\pacote.zip"
    Expand-Archive "$tmp\pacote.zip" $app -Force
    Write-Host "   pacote incluído: $((Get-Content "$app\pacote.json" -Raw -Encoding UTF8))"
} else {
    Write-Host "   sem pacote de dados: instalador genérico"
}

Write-Host "== OBS e Tailscale"
$h = @{ Authorization = "Bearer $env:GH_TOKEN" }
$rel = Invoke-RestMethod "https://api.github.com/repos/obsproject/obs-studio/releases/latest" -Headers $h
$obs = $rel.assets | Where-Object { $_.name -match 'Windows.*Installer\.exe$' -and $_.name -notmatch 'arm64' } | Select-Object -First 1
Write-Host "   $($obs.name)"
Invoke-WebRequest $obs.browser_download_url -OutFile "$extras\obs-setup.exe"
$ts = Invoke-RestMethod "https://pkgs.tailscale.com/stable/?mode=json"
$msi = $ts.MSIs.amd64
Write-Host "   $msi"
Invoke-WebRequest "https://pkgs.tailscale.com/stable/$msi" -OutFile "$extras\tailscale-setup.msi"

Remove-Item -Recurse -Force $tmp
Get-ChildItem dist -Directory | ForEach-Object {
    $mb = [math]::Round((Get-ChildItem $_.FullName -Recurse -File | Measure-Object Length -Sum).Sum / 1MB)
    Write-Host "   $($_.Name): $mb MB"
}
