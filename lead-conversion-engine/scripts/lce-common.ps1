# Shared helpers for the LCE PowerShell scripts. Dot-source it:  . "$PSScriptRoot\lce-common.ps1"
$ErrorActionPreference = 'Stop'
$Root      = Split-Path -Parent $PSScriptRoot
$DockerDir = Join-Path $Root 'docker'
$EnvFile   = Join-Path $DockerDir '.env'
$LocalHook = 'http://localhost:5678/webhook'

function Read-DotEnv {
    if (-not (Test-Path $EnvFile)) { throw "Missing $EnvFile. Copy docker\.env.example to docker\.env and fill it in." }
    $h = @{}
    foreach ($line in Get-Content $EnvFile) {
        $l = $line.Trim()
        if ($l -and -not $l.StartsWith('#') -and $l.Contains('=')) {
            $i = $l.IndexOf('=')
            $h[$l.Substring(0, $i).Trim()] = $l.Substring($i + 1).Trim().Trim('"')
        }
    }
    return $h
}

function Invoke-Compose {
    # Runs "docker compose <args>" inside the docker folder so it picks up .env
    Push-Location $DockerDir
    try {
        & docker compose @args
        if ($LASTEXITCODE -ne 0) { throw "docker compose $($args -join ' ') failed (exit $LASTEXITCODE)" }
    } finally { Pop-Location }
}

function Invoke-Sql([string]$Sql) {
    $e = Read-DotEnv
    Push-Location $DockerDir
    try {
        $out = & docker compose exec -T postgres psql -U $e.POSTGRES_USER -d lce -At -c $Sql
        if ($LASTEXITCODE -ne 0) { throw "SQL failed: $Sql" }
        return ($out -join "`n").Trim()
    } finally { Pop-Location }
}

function Get-AdminKey { return Invoke-Sql "SELECT value FROM lce.settings WHERE key = 'admin_key';" }

function Get-ClientSecret([string]$Client) {
    $safe = $Client -replace "[^a-zA-Z0-9_-]", ''
    $s = Invoke-Sql "SELECT webhook_secret FROM lce.clients WHERE client_slug = '$safe' OR location_id = '$safe';"
    if (-not $s) { throw "Client '$Client' not found. Run onboard-client.ps1 first." }
    return $s
}

function Write-Utf8NoBom([string]$Path, [string]$Text) {
    [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding $false))
}

function Invoke-LcePost([string]$Path, $BodyObject, [hashtable]$Headers) {
    $json = if ($BodyObject -is [string]) { $BodyObject } else { $BodyObject | ConvertTo-Json -Depth 20 }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
    try {
        return Invoke-RestMethod -Method Post -Uri "$LocalHook/$Path" -Headers $Headers -ContentType 'application/json; charset=utf-8' -Body $bytes -TimeoutSec 120
    } catch {
        $msg = $_.ErrorDetails.Message
        if (-not $msg) { $msg = $_.Exception.Message }
        Write-Host "Request to /$Path failed: $msg" -ForegroundColor Red
        throw
    }
}

function Wait-N8n {
    Write-Host 'Waiting for n8n to be ready' -NoNewline
    for ($i = 0; $i -lt 90; $i++) {
        try {
            $r = Invoke-WebRequest -Uri 'http://localhost:5678/healthz' -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { Write-Host ' ready.' -ForegroundColor Green; return }
        } catch { }
        Write-Host '.' -NoNewline
        Start-Sleep -Seconds 2
    }
    throw 'n8n did not become ready in 3 minutes. Check: docker compose logs n8n'
}
