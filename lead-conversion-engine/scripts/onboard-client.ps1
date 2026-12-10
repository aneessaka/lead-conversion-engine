# Onboard (or re-check) a client sub-account.
#   powershell -ExecutionPolicy Bypass -File .\scripts\onboard-client.ps1 -ProfilePath .\config\clients\sunpeak-solar.json
param([Parameter(Mandatory = $true)][string]$ProfilePath)
. "$PSScriptRoot\lce-common.ps1"

$profileJson = Get-Content $ProfilePath -Raw
$admin = Get-AdminKey
$res = Invoke-LcePost 'lce/admin/onboard' $profileJson @{ 'x-lce-admin-key' = $admin }

Write-Host ''
Write-Host "Client: $($res.client)   Status: $($res.status)" -ForegroundColor $(if ($res.ok) { 'Green' } else { 'Yellow' })
foreach ($c in $res.checks) {
    $mark = if ($c.pass) { '[OK]  ' } elseif ($c.critical) { '[FAIL]' } else { '[WARN]' }
    $color = if ($c.pass) { 'Green' } elseif ($c.critical) { 'Red' } else { 'Yellow' }
    Write-Host "$mark $($c.item)  - $($c.detail)" -ForegroundColor $color
}
Write-Host ''
$res.next_steps | ForEach-Object { Write-Host " -> $_" }
