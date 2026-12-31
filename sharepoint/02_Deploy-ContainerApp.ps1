<#
.SYNOPSIS
    Stellt die Companion-Web-App "idportal-web" als Azure Container App im
    Always-Free-Kontingent bereit (Scale-to-Zero, Entra ID Easy Auth & optionale M365/Azure-Free-Tier-Dienste).
#>
param(
    [Parameter(Mandatory = $true)][string]$ResourceGroup,
    [Parameter(Mandatory = $true)][string]$EnvironmentName,
    [Parameter(Mandatory = $true)][string]$Image,
    [Parameter(Mandatory = $true)][string]$TenantId,
    [Parameter(Mandatory = $true)][string]$ClientId,
    [Parameter(Mandatory = $true)][string]$ClientSecret,
    [string]$AppName = "idportal-web",
    [string]$SpSiteHost = "familiefreiheit.sharepoint.com",
    [string]$SpSitePath = "/sites/invoicedesk-portal",
    [string]$M365Mailbox = "",
    [string]$TeamsWebhookUrl = "",
    [string]$AzureDocIntelEndpoint = "",
    [string]$AzureDocIntelKey = "",
    [string]$AppInsightsConn = ""
)

$ErrorActionPreference = "Stop"

# Optionales Azure Free-Tier Kontingent: min-replicas 0 (Scale-to-Zero -> 0 EUR bei normaler privater Nutzung)
$secrets = @("graph-secret=$ClientSecret")
$envVars = @(
    "GRAPH_TENANT_ID=$TenantId",
    "GRAPH_CLIENT_ID=$ClientId",
    "GRAPH_CLIENT_SECRET=secretref:graph-secret",
    "SP_SITE_HOST=$SpSiteHost",
    "SP_SITE_PATH=$SpSitePath",
    "AUTH_MODE=easyauth",
    "PORT=8080"
)
if ($M365Mailbox) { $envVars += "M365_MAILBOX=$M365Mailbox" }
if ($TeamsWebhookUrl) { $secrets += "teams-hook=$TeamsWebhookUrl"; $envVars += "TEAMS_WEBHOOK_URL=secretref:teams-hook" }
if ($AzureDocIntelEndpoint -and $AzureDocIntelKey) {
    $secrets += "docintel-key=$AzureDocIntelKey"
    $envVars += "AZURE_DOCINTEL_ENDPOINT=$AzureDocIntelEndpoint"
    $envVars += "AZURE_DOCINTEL_KEY=secretref:docintel-key"
}
if ($AppInsightsConn) { $envVars += "APPLICATIONINSIGHTS_CONNECTION_STRING=$AppInsightsConn" }

az containerapp create `
    --name $AppName `
    --resource-group $ResourceGroup `
    --environment $EnvironmentName `
    --image $Image `
    --target-port 8080 `
    --ingress external `
    --min-replicas 0 `
    --max-replicas 2 `
    --cpu 0.5 `
    --memory 1.0Gi `
    --secrets $secrets `
    --env-vars $envVars

# Empfehlung (Prio 1 Sicherheit): Eingebautes Microsoft Entra ID Login ("Easy Auth") aktivieren
Write-Host "`n[!] Bitte direkt im Anschluss im Azure Portal unter '$AppName -> Authentication' Microsoft Entra ID aktivieren" -ForegroundColor Yellow
Write-Host "    (Tenant: $TenantId, Unauthenticated requests: HTTP 302 redirect to login)." -ForegroundColor Yellow
Write-Host "[OK] Container App $AppName im Always-Free-Setup (min-replicas 0) bereitgestellt." -ForegroundColor Green
