# Infraestructura del proyecto en Azure Container Apps:
# grupo de recursos, Log Analytics, ACR, identidad con AcrPull, entorno y 4 apps (3 agencias internas + agente público).

locals {
  agencias = toset(["viajaya", "travelplus", "mundotour"])

  # Primer apply (imagen_tag vacío): el ACR aún está vacío, así que las apps arrancan con la imagen pública
  # de prueba de Microsoft, que escucha en el puerto 80. Con imagen_tag, usan las del ACR (puerto 8000).
  placeholder = var.imagen_tag == ""
  puerto      = local.placeholder ? 80 : 8000

  imagen = {
    for app in concat(tolist(local.agencias), ["agente"]) :
    app => local.placeholder ? "mcr.microsoft.com/k8se/quickstart:latest" : "${azurerm_container_registry.acr.login_server}/${app}:${var.imagen_tag}"
  }

  etiquetas = { proyecto = "AgenteComparadorDeOfertas", entorno = "formacion" }
}

# Sufijo aleatorio para los nombres que deben ser únicos en todo Azure (el ACR)
resource "random_string" "sufijo" {
  length  = 5
  upper   = false
  special = false
}

resource "azurerm_resource_group" "rg" {
  name     = "rg-${var.prefijo}"
  location = var.ubicacion
  tags     = local.etiquetas
}

resource "azurerm_log_analytics_workspace" "logs" {
  name                = "log-${var.prefijo}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.etiquetas
}

# Application Insights sobre el mismo Log Analytics: trazas, dependencias, logs y métricas del agente
resource "azurerm_application_insights" "appi" {
  name                = "appi-${var.prefijo}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  workspace_id        = azurerm_log_analytics_workspace.logs.id
  application_type    = "web"
  tags                = local.etiquetas
}

resource "azurerm_container_registry" "acr" {
  name                = "acragenteofertas${random_string.sufijo.result}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "Basic"
  admin_enabled       = false # sin usuario y contraseña: las apps entran con su identidad
  tags                = local.etiquetas
}

# Identidad administrada de las apps, con permiso solo para descargar imágenes del ACR
resource "azurerm_user_assigned_identity" "apps" {
  name                = "id-${var.prefijo}"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  tags                = local.etiquetas
}

resource "azurerm_role_assignment" "acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.apps.principal_id
}

resource "azurerm_container_app_environment" "entorno" {
  name                       = "cae-${var.prefijo}"
  location                   = azurerm_resource_group.rg.location
  resource_group_name        = azurerm_resource_group.rg.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.logs.id
  tags                       = local.etiquetas

  # Azure crea los entornos nuevos con el perfil "Consumption" (pago por uso, escala a cero).
  # Se declara aquí para que Terraform no intente quitarlo en cada apply.
  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

# --- Agencias: ingress interno (solo accesibles desde el entorno, en http://<nombre>) ---
resource "azurerm_container_app" "agencia" {
  for_each = local.agencias

  name                         = each.key
  container_app_environment_id = azurerm_container_app_environment.entorno.id
  resource_group_name          = azurerm_resource_group.rg.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.etiquetas

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.apps.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.apps.id
  }

  ingress {
    external_enabled = false
    target_port      = local.puerto
    # El agente las llama por http://<nombre> dentro del entorno; sin esto, Azure respondería con una
    # redirección a https que el cliente httpx no sigue. El tráfico no sale de la red del entorno.
    allow_insecure_connections = true
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0 # escala a cero: sin peticiones, no hay réplicas
    max_replicas = 1

    container {
      name   = each.key
      image  = local.imagen[each.key]
      cpu    = 0.25
      memory = "0.5Gi"
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull]
}

# --- Agente: ingress externo (URL pública), secretos y URLs de las agencias ---
resource "azurerm_container_app" "agente" {
  name                         = "agente"
  container_app_environment_id = azurerm_container_app_environment.entorno.id
  resource_group_name          = azurerm_resource_group.rg.name
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"
  tags                         = local.etiquetas

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.apps.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.apps.id
  }

  secret {
    name  = "openai-api-key"
    value = var.openai_api_key
  }

  secret {
    name  = "api-key-agente"
    value = var.api_key_agente
  }

  secret {
    name  = "appinsights-connection-string"
    value = azurerm_application_insights.appi.connection_string
  }

  ingress {
    external_enabled = true
    target_port      = local.puerto
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = 0
    max_replicas = 2

    container {
      name   = "agente"
      image  = local.imagen["agente"]
      cpu    = 0.5
      memory = "1Gi"

      env {
        name        = "OPENAI_API_KEY"
        secret_name = "openai-api-key"
      }
      env {
        name        = "API_KEY_AGENTE"
        secret_name = "api-key-agente"
      }
      env {
        # Si existe, el agente envía trazas, logs y métricas a Application Insights (app/core/telemetria.py)
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights-connection-string"
      }
      env {
        # Nombre del servicio en Application Insights (cloud_RoleName)
        name  = "OTEL_SERVICE_NAME"
        value = "agente"
      }
      env {
        name  = "OPENAI_ENDPOINT"
        value = var.openai_endpoint
      }
      env {
        name  = "OPENAI_DEPLOYMENT"
        value = var.openai_deployment
      }
      env {
        name  = "URL_VIAJAYA"
        value = "http://viajaya"
      }
      env {
        name  = "URL_TRAVELPLUS"
        value = "http://travelplus"
      }
      env {
        name  = "URL_MUNDOTOUR"
        value = "http://mundotour"
      }
      env {
        # Más margen que en local: una agencia escalada a cero tarda unos segundos en arrancar
        name  = "TIMEOUT_AGENCIAS_S"
        value = "15"
      }
    }
  }

  depends_on = [azurerm_role_assignment.acr_pull]
}
