# PowerShell wrapper for cross-platform bootstrap.py
param(
    [switch]$DryRun,
    [switch]$CopyRule
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyScript = Join-Path $scriptDir "bootstrap.py"

$argsList = @($pyScript)
if ($DryRun) { $argsList += "--dry-run" }
if ($CopyRule) { $argsList += "--copy-rule" }

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $python) {
    Write-Error "Python 3.10+ is required to run bootstrap.py."
    exit 1
}

& $python.Source @argsList
exit $LASTEXITCODE
