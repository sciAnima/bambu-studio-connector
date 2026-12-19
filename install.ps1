# Installs the Bambu Studio settings connector for Claude Desktop and runs the self-test.
# Run from this folder:  powershell -ExecutionPolicy Bypass -File .\install.ps1
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

$py = (Get-Command py -ErrorAction SilentlyContinue)
if (-not $py) { $py = (Get-Command python -ErrorAction SilentlyContinue) }
if (-not $py) { throw "Python not found. Install Python 3.11+ from python.org (tick 'Add python.exe to PATH')." }
$py = $py.Source
Write-Host "Python: $py"

& $py -m pip install --user -r "$here\requirements.txt"

# Register in Claude Desktop (backs up the old config first)
$cfgDir = Join-Path $env:APPDATA "Claude"
$cfg = Join-Path $cfgDir "claude_desktop_config.json"
New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
if (Test-Path $cfg) {
    Copy-Item $cfg "$cfg.bak-$(Get-Date -Format yyyyMMdd-HHmmss)"
    $json = Get-Content $cfg -Raw | ConvertFrom-Json
} else { $json = [pscustomobject]@{} }
if (-not $json.PSObject.Properties["mcpServers"]) { $json | Add-Member mcpServers ([pscustomobject]@{}) }
$entry = [pscustomobject]@{ command = $py; args = @("$here\run_server.py") }
$exe = "C:\Program Files\Bambu Studio\bambu-studio.exe"
if (Test-Path $exe) { $entry | Add-Member env ([pscustomobject]@{ BAMBU_STUDIO_EXE = $exe }) }
$json.mcpServers | Add-Member -Force "bambu-studio" $entry
[IO.File]::WriteAllText($cfg, ($json | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))  # no BOM
Write-Host "Registered 'bambu-studio' in $cfg"

& $py "$here\selftest.py"
Write-Host "Restart Claude Desktop to load the connector."
