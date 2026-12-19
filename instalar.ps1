# Instalador do PC Monitor — rode pelo instalar.cmd (dois cliques).
# O que faz:
#   1. confere se o Python 3 está instalado;
#   2. (como administrador) põe o seu usuário no grupo "Performance Log Users" — para o FPS (PresentMon)
#      e libera a porta 8090 no firewall só para a rede local;
#   3. cria o atalho na pasta Inicializar, para o painel abrir com o Windows;
#   4. abre o LibreHardwareMonitor e o painel.
param([switch]$Elevado, [string]$Usuario)

$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path

function Passo($t) { Write-Host "`n>> $t" -ForegroundColor DarkYellow }

if ($Elevado) {
  # ---------------- parte que roda como administrador ----------------
  try {
    Get-ChildItem $raiz -Recurse -File | Unblock-File
    $grp = Get-LocalGroup -SID 'S-1-5-32-559'   # Performance Log Users (qualquer idioma)
    if (-not (Get-LocalGroupMember -Group $grp | Where-Object Name -eq $Usuario)) {
      Add-LocalGroupMember -Group $grp -Member $Usuario
    }
    if (-not (Get-NetFirewallRule -DisplayName 'PC Monitor (8090)' -ErrorAction SilentlyContinue)) {
      New-NetFirewallRule -DisplayName 'PC Monitor (8090)' -Direction Inbound -Protocol TCP -LocalPort 8090 `
        -RemoteAddress LocalSubnet -Action Allow -Profile Any | Out-Null
    }
    'ok' | Out-File "$env:TEMP\pcmonitor-instalar.txt"
  } catch {
    "erro: $_" | Out-File "$env:TEMP\pcmonitor-instalar.txt"
  }
  exit
}

Write-Host "PC Monitor — instalação" -ForegroundColor DarkYellow

Passo "Conferindo os arquivos"
if (-not (Test-Path "$raiz\LibreHardwareMonitor\LibreHardwareMonitor.exe") -or -not (Test-Path "$raiz\PresentMon\PresentMon.exe")) {
  Write-Host "Faltam as pastas LibreHardwareMonitor e/ou PresentMon. Baixe o zip completo em" -ForegroundColor Red
  Write-Host "https://github.com/FelipeFares/pc-monitor/releases/latest" -ForegroundColor Red
  exit 1
}
if (-not (Test-Path "$raiz\LibreHardwareMonitor\LibreHardwareMonitor.config")) {
  Copy-Item "$raiz\extras\LibreHardwareMonitor.config" "$raiz\LibreHardwareMonitor\"
}
Write-Host "ok"

Passo "Conferindo o Python"
$py = Get-Command pythonw, pyw -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $py) {
  Write-Host "Python 3 não encontrado. Instale em https://www.python.org/downloads/ marcando 'Add python.exe to PATH' e rode de novo." -ForegroundColor Red
  exit 1
}
Write-Host "ok: $($py.Source)"
$pyc = Get-Command python, py -ErrorAction SilentlyContinue | Select-Object -First 1
if ($pyc) {
  & $pyc.Source -c "import cryptography" 2>$null
  if ($LASTEXITCODE -eq 0) { Write-Host "ok: cryptography (https)" }
  else { Write-Host "aviso: falta o pacote cryptography; sem ele o painel fica em http e não instala como app no tablet. Rode: python -m pip install cryptography" -ForegroundColor Yellow }
}

Passo "Conferindo a placa de vídeo NVIDIA"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { Write-Host "ok: nvidia-smi encontrado" }
else { Write-Host "aviso: nvidia-smi não encontrado — o painel funciona, mas sem dados da GPU (só NVIDIA é suportada)." -ForegroundColor Yellow }

Passo "Permissões (vai aparecer o pedido do Windows — clique em Sim)"
$eu = [Security.Principal.WindowsIdentity]::GetCurrent().Name
Remove-Item "$env:TEMP\pcmonitor-instalar.txt" -ErrorAction SilentlyContinue
Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList @(
  '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$($MyInvocation.MyCommand.Path)`"", '-Elevado', '-Usuario', "`"$eu`"")
$res = Get-Content "$env:TEMP\pcmonitor-instalar.txt" -ErrorAction SilentlyContinue
if ($res -eq 'ok') { Write-Host "ok: grupo 'Performance Log Users' e firewall da porta 8090" }
else { Write-Host "falhou: $res" -ForegroundColor Red }

Passo "Iniciar com o Windows"
$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'PC Monitor.lnk'
$w = New-Object -ComObject WScript.Shell
$s = $w.CreateShortcut($lnk)
$s.TargetPath = 'wscript.exe'
$s.Arguments = "`"$raiz\iniciar.vbs`""
$s.WorkingDirectory = $raiz
$s.Save()
Write-Host "ok: $lnk"

Passo "Abrindo o LibreHardwareMonitor (aceite o pedido do Windows e a instalação do driver PawnIO)"
Start-Process "$raiz\LibreHardwareMonitor\LibreHardwareMonitor.exe" -WorkingDirectory "$raiz\LibreHardwareMonitor" -Verb RunAs
Write-Host "Depois, no ícone dele perto do relógio: Options -> Run On Windows Startup"

Passo "Iniciando o painel"
Start-Process wscript.exe -ArgumentList "`"$raiz\iniciar.vbs`""
Start-Sleep 3
$ips = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -match '^(192\.168|10\.|172\.(1[6-9]|2\d|3[01]))' -and $_.PrefixOrigin -ne 'WellKnown' }
Write-Host "`nPronto! Abra no tablet/celular (mesma rede Wi-Fi):" -ForegroundColor Green
foreach ($ip in $ips) { Write-Host "   https://$($ip.IPAddress):8090   ($($ip.InterfaceAlias))" -ForegroundColor Green }
Write-Host "Na primeira vez, instale o certificado no tablet: abra http://IP-DO-PC:8090/ca.crt nele (README, seção HTTPS)."
Write-Host "`nO FPS só aparece depois de reiniciar o Windows (a permissão nova vale a partir do próximo login)."
Start-Process "http://127.0.0.1:8090"
