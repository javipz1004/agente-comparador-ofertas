# Construye las 4 imagenes EN AZURE (az acr build: no hace falta Docker en el ordenador) y las sube al ACR.
# (Sin tildes: PowerShell 5 lee los .ps1 sin BOM con otra codificacion.)
# Uso, desde la raiz del proyecto:  .\infra\scripts\construir_imagenes.ps1 -Acr <nombre-del-acr> -Tag 1
param(
    [Parameter(Mandatory = $true)][string]$Acr,
    [Parameter(Mandatory = $true)][string]$Tag
)
$ErrorActionPreference = "Stop"

foreach ($agencia in "viajaya", "travelplus", "mundotour") {
    Write-Host "== $agencia ==" -ForegroundColor Cyan
    az acr build --registry $Acr --image "${agencia}:$Tag" --file "agencias/$agencia/Dockerfile" agencias
    if ($LASTEXITCODE -ne 0) { throw "Fallo la imagen de $agencia" }
}

Write-Host "== agente ==" -ForegroundColor Cyan
az acr build --registry $Acr --image "agente:$Tag" agente
if ($LASTEXITCODE -ne 0) { throw "Fallo la imagen del agente" }

Write-Host "Imagenes en el ACR:" -ForegroundColor Green
az acr repository list --name $Acr -o table
