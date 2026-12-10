# Load an old-customer list into the reactivation queue (nothing is sent yet).
#   powershell -ExecutionPolicy Bypass -File .\scripts\upload-dbr.ps1 -Client sunpeak-solar -Csv .\data\dbr_sunpeak_solar.csv -Batch winter-2026
param(
    [Parameter(Mandatory = $true)][string]$Client,
    [Parameter(Mandatory = $true)][string]$Csv,
    [string]$Batch = ('dbr-' + (Get-Date -Format 'yyyy-MM-dd'))
)
. "$PSScriptRoot\lce-common.ps1"

$csvText = [System.IO.File]::ReadAllText((Resolve-Path $Csv))
$admin = Get-AdminKey
$res = Invoke-LcePost 'lce/admin/dbr-upload' @{ client = $Client; batch_label = $Batch; csv = $csvText } @{ 'x-lce-admin-key' = $admin }
Write-Host "Batch $($res.batch_label): received $($res.received), queued $($res.queued), skipped $($res.skipped), already in queue $($res.already_in_queue)" -ForegroundColor Green
Write-Host $res.next
