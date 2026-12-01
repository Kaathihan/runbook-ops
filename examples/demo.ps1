$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir
$Cli = Join-Path $RepoDir ".venv\Scripts\runbook-ops.exe"
if (-not (Test-Path $Cli)) {
    $Cli = "runbook-ops"
}

$WorkDir = Join-Path ([System.IO.Path]::GetTempPath()) ("runbook-ops-demo-" + [System.Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null

try {
    Write-Host "Running runbook-ops demo in $WorkDir..."
    $RunbookJson = Join-Path $WorkDir "offboard.json"
    $StateDb = Join-Path $WorkDir "state.db"
    $TicketMd = Join-Path $WorkDir "ticket-note.md"

    & $Cli init-sample `
        --out $RunbookJson `
        --type offboarding `
        --client "Acme Corp" `
        --user "jdoe@acme.example" `
        --ticket "PSA-1042"

    & $Cli plan --runbook $RunbookJson --state $StateDb
    & $Cli apply --runbook $RunbookJson --state $StateDb --auto-approve --ticket-md $TicketMd

    Write-Host ""
    Write-Host "Generated files in ${WorkDir}:"
    Get-ChildItem $WorkDir | Format-Table Name, Length
} finally {
    Remove-Item -Path $WorkDir -Recurse -Force -ErrorAction SilentlyContinue
}
