param(
    [string]$Run = ".\\.venv\\Scripts\\python.exe scheduler/run_nudge_cycle.py --status",
    [string]$EnvFile = ".env.local"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "Env file not found: $EnvFile"
}

Get-Content -LiteralPath $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if (-not $line -or $line.StartsWith("#")) {
        return
    }

    if ($line -notmatch "^([A-Za-z_][A-Za-z0-9_]*)=(.*)$") {
        return
    }

    $name = $Matches[1]
    $value = $Matches[2]

    # Remove optional surrounding quotes for convenience.
    if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
        $value = $value.Substring(1, $value.Length - 2)
    }

    Set-Item -Path "Env:$name" -Value $value
}

Invoke-Expression $Run
exit $LASTEXITCODE
