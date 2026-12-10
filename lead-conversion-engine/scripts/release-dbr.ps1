# Release the next reactivation batch now instead of waiting for the 30-minute schedule.
# -Force ignores the business-hours window (use it for demos). The daily cap still applies.
#   powershell -ExecutionPolicy Bypass -File .\scripts\release-dbr.ps1 -Client sunpeak-solar -Force
param([Parameter(Mandatory = $true)][string]$Client, [switch]$Force)
. "$PSScriptRoot\lce-common.ps1"

$admin = Get-AdminKey
Invoke-LcePost 'lce/admin/dbr-release-now' @{ client = $Client; force = [bool]$Force } @{ 'x-lce-admin-key' = $admin } | Out-Null
Start-Sleep -Seconds 8
$safe = $Client -replace "[^a-zA-Z0-9_-]", ''
$stats = Invoke-Sql "SELECT q.status || ': ' || count(*) FROM lce.dbr_queue q JOIN lce.clients c USING (location_id) WHERE c.client_slug = '$safe' GROUP BY q.status ORDER BY 1;"
Write-Host "Queue for ${Client}:" -ForegroundColor Green
Write-Host $stats
