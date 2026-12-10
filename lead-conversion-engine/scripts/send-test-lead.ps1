# Send a test lead into a client through the Lead Intake API (LCE-01).
# Put YOUR OWN mobile number with -Phone so you receive the speed-to-lead SMS and can reply to the AI.
#   powershell -ExecutionPolicy Bypass -File .\scripts\send-test-lead.ps1 -Client sunpeak-solar -Index 0 -Phone "+61 4xx xxx xxx" -Email you@gmail.com
param(
    [Parameter(Mandatory = $true)][string]$Client,
    [int]$Index = 0,
    [string]$Phone,
    [string]$Email
)
. "$PSScriptRoot\lce-common.ps1"

$leads = Get-Content (Join-Path $Root 'data\test_leads.json') -Raw | ConvertFrom-Json
$lead = $leads.$Client[$Index]
if (-not $lead) { throw "No test lead #$Index for $Client in data\test_leads.json" }
$lead | Add-Member -NotePropertyName client -NotePropertyValue $Client -Force
if ($Phone) { $lead.phone = $Phone }
if ($Email) { $lead.email = $Email }

$secret = Get-ClientSecret $Client
$res = Invoke-LcePost 'lce/intake' $lead @{ 'x-lce-key' = $secret }
Write-Host "Lead sent: $($lead.full_name) -> contact $($res.contact_id) (new: $($res.is_new))" -ForegroundColor Green
Write-Host 'GHL WF01 Speed to Lead should fire within a few seconds. Watch the contact in GHL and the LCE-02 execution in n8n.'
