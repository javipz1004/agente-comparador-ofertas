output "url_agente" {
  description = "URL pública del agente"
  value       = "https://${azurerm_container_app.agente.ingress[0].fqdn}"
}

output "acr_nombre" {
  description = "Nombre del Container Registry (para az acr build)"
  value       = azurerm_container_registry.acr.name
}

output "grupo_de_recursos" {
  value = azurerm_resource_group.rg.name
}

output "application_insights" {
  description = "Nombre del recurso de Application Insights"
  value       = azurerm_application_insights.appi.name
}
