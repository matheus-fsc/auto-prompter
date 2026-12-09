# Atalho "Importar roteiro": escolhe o arquivo .md e importa (preparar.py texto + build.py).
Set-Location -Path $PSScriptRoot
Add-Type -AssemblyName System.Windows.Forms
$py = Join-Path $PSScriptRoot "python\python.exe"
if (-not (Test-Path $py)) { $py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe" }
$env:PYTHONUTF8 = "1"

$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Title = "Escolha o roteiro (.md ou .txt)"
$d.Filter = "Roteiro (*.md;*.txt)|*.md;*.txt|Todos os arquivos (*.*)|*.*"
$d.InitialDirectory = [Environment]::GetFolderPath("MyDocuments")
if ($d.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { exit 0 }

Write-Host "Importando $($d.FileName)..."
& $py preparar.py texto $d.FileName
if ($LASTEXITCODE -eq 0) {
    & $py -I build.py | Out-Null
    Write-Host ""
    Write-Host "Roteiro importado. Se o Auto Prompter já estava aberto, feche o teleprompter e o OBS," -ForegroundColor Green
    Write-Host "rode 'iniciar.bat --parar' (ou reinicie o computador) e abra o Auto Prompter de novo." -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "Não deu para importar. Confira o formato em exemplos\roteiro-exemplo.md." -ForegroundColor Red
}
Read-Host "Aperte Enter para fechar"
