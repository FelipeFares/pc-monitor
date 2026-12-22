# Remove o que o instalar.ps1 criou. Rode com: botão direito -> "Executar com o PowerShell".
$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'PC Monitor.lnk'
Remove-Item $lnk -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "name='pythonw.exe' or name='pyw.exe'" |
  Where-Object CommandLine -match 'server\.py' | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-Process PresentMon -ErrorAction SilentlyContinue | Stop-Process -Force
logman stop pcmonitor_8090 -ets | Out-Null   # senão a sessão de captura fica no Windows e atrapalha outros programas
Write-Host "Atalho removido e painel parado."
Write-Host "Para tirar a regra de firewall e o grupo (como administrador):"
Write-Host "  Remove-NetFirewallRule -DisplayName 'PC Monitor (8090)'"
Write-Host "  Remove-LocalGroupMember -SID S-1-5-32-559 -Member $([Security.Principal.WindowsIdentity]::GetCurrent().Name)"
Write-Host "LibreHardwareMonitor: desmarque Options -> Run On Windows Startup nele."
