# First-time setup (and re-run after you update the workflows).
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
. "$PSScriptRoot\lce-common.ps1"

$e = Read-DotEnv
foreach ($k in 'POSTGRES_USER','POSTGRES_PASSWORD','N8N_ENCRYPTION_KEY','PUBLIC_DOMAIN','NGROK_AUTHTOKEN','ANTHROPIC_API_KEY') {
    if (-not $e[$k] -or $e[$k] -like 'change-me*' -or $e[$k] -like 'paste*' -or $e[$k] -like '*paste-your-key*' -or $e[$k] -eq 'your-name.ngrok-free.app') {
        throw "Fill $k in docker\.env first."
    }
}

Write-Host '1/6 Starting Postgres, n8n and ngrok...' -ForegroundColor Cyan
Invoke-Compose up -d
Wait-N8n

Write-Host '2/6 Importing credentials (Postgres + Claude)...' -ForegroundColor Cyan
$creds = @(
    @{ id = 'LCEpostgres00001'; name = 'LCE Postgres'; type = 'postgres'
       data = @{ host = 'postgres'; port = 5432; database = 'lce'; user = $e.POSTGRES_USER; password = $e.POSTGRES_PASSWORD; ssl = 'disable' } },
    @{ id = 'LCEanthropic0001'; name = 'LCE Anthropic'; type = 'anthropicApi'
       data = @{ apiKey = $e.ANTHROPIC_API_KEY; url = 'https://api.anthropic.com' } }
)
$tmpDir = Join-Path $DockerDir 'tmp'
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
$tmp = Join-Path $tmpDir 'lce-creds.json'
Write-Utf8NoBom $tmp (ConvertTo-Json -InputObject $creds -Depth 6)
try {
    Invoke-Compose exec -T n8n n8n import:credentials --input=/lce-tmp/lce-creds.json
} finally {
    Remove-Item $tmp -ErrorAction SilentlyContinue   # the API key never stays on disk
}

Write-Host '3/6 Importing LCE workflows...' -ForegroundColor Cyan
Invoke-Compose exec -T n8n n8n import:workflow --separate --input=/import/workflows

Write-Host '4/6 Publishing (activating) workflows...' -ForegroundColor Cyan
Get-ChildItem (Join-Path $Root 'n8n\workflows') -Filter *.json | ForEach-Object {
    $wf = Get-Content $_.FullName -Raw | ConvertFrom-Json
    Write-Host "   $($wf.name)"
    Invoke-Compose exec -T n8n n8n publish:workflow --id=$($wf.id)
}

Write-Host '5/6 Restarting n8n so the webhooks go live...' -ForegroundColor Cyan
Invoke-Compose restart n8n
Wait-N8n

Write-Host '6/6 Done.' -ForegroundColor Green
$admin = Get-AdminKey
Write-Host ''
Write-Host "n8n editor:        http://localhost:5678  (create your owner account on first visit)"
Write-Host "Public webhook URL: https://$($e.PUBLIC_DOMAIN)/webhook/..."
Write-Host "Admin key:          $admin   (used by onboard-client.ps1 and upload-dbr.ps1)"
Write-Host ''
Write-Host 'Paste these into your GHL snapshot workflows (Webhook actions):' -ForegroundColor Yellow
Write-Host "  WF01 Speed to Lead      -> https://$($e.PUBLIC_DOMAIN)/webhook/lce/new-lead"
Write-Host "  WF03 Inbound Reply      -> https://$($e.PUBLIC_DOMAIN)/webhook/lce/inbound-reply"
Write-Host "  WF06/WF07 Nudges        -> https://$($e.PUBLIC_DOMAIN)/webhook/lce/stalled-nudge"
Write-Host "  WF11 Won                -> https://$($e.PUBLIC_DOMAIN)/webhook/lce/opportunity-won"
Write-Host "  External lead sources   -> https://$($e.PUBLIC_DOMAIN)/webhook/lce/intake"
