# Captures the REAL packets of a HoneyIOS attack with Wireshark's engine (dumpcap)
# and opens the result in Wireshark. Proves the SSH traffic is genuine, not simulated.
#   powershell -ExecutionPolicy Bypass -File scripts/capture-attack.ps1
#
param(
  [int]$Duration = 18,
  [int]$Port = 2222,
  [string]$Collector = 'http://127.0.0.1:4000'
)

$ErrorActionPreference = 'Stop'

# Locate Wireshark
$wsDir = @('C:\Program Files\Wireshark', 'C:\Program Files (x86)\Wireshark') | Where-Object { Test-Path "$_\dumpcap.exe" } | Select-Object -First 1
if (-not $wsDir) { Write-Error 'Wireshark not found. Install it from https://www.wireshark.org/'; exit 1 }
$dumpcap = "$wsDir\dumpcap.exe"
$tshark = "$wsDir\tshark.exe"
$wireshark = "$wsDir\Wireshark.exe"

$iface = (& $tshark -D 2>$null | Select-String -Pattern 'loopback' | Select-Object -First 1)
if ($iface) { $ifaceName = ($iface -replace '^\s*\d+\.\s*', '') -replace '\s*\(.*$', '' }
if (-not $ifaceName) { $ifaceName = '\Device\NPF_Loopback' }

$dir = Join-Path $PSScriptRoot '..\data\captures'
New-Item -ItemType Directory -Force $dir | Out-Null
$pcap = Join-Path $dir ("attack-{0:yyyyMMdd-HHmmss}.pcap" -f (Get-Date))

Write-Host "Interface : $ifaceName"
Write-Host "Output    : $pcap"
Write-Host ''

Invoke-RestMethod "$Collector/api/demo/reset" -Method Post | Out-Null
Start-Sleep -Seconds 4

Write-Host "Capturing TCP port $Port for $Duration s..."
$job = Start-Job { & $using:dumpcap -i $using:ifaceName -f "tcp port $using:Port" -a "duration:$using:Duration" -w $using:pcap 2>&1 | Out-Null }
Start-Sleep -Seconds 2

Write-Host 'Launching the AI attack...'
Invoke-RestMethod "$Collector/api/attack/start" -Method Post | Out-Null

Wait-Job $job -Timeout ($Duration + 15) | Out-Null
Remove-Job $job -Force

if (-not (Test-Path $pcap)) { Write-Error 'No capture produced.'; exit 1 }
$count = (& $tshark -r $pcap 2>$null | Measure-Object).Count
Write-Host ''
Write-Host "Captured $count real packets ($([math]::Round((Get-Item $pcap).Length/1KB,1)) KB)."
Write-Host 'Opening in Wireshark...'
Start-Process $wireshark -ArgumentList $pcap
