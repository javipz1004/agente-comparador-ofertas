# Panel (workbook) y alertas de Application Insights.
# Las métricas agente.* las envía el agente (agente/app/core/telemetria.py). En customMetrics, "value" es la suma
# de cada envío y "valueCount" el número de valores: la media de un histograma es sum(value) / sum(valueCount).

locals {
  # Consultas KQL del panel: título, consulta y tipo de gráfico
  consultas_panel = [
    {
      titulo  = "Peticiones a /chat por tipo de respuesta"
      grafico = "barchart"
      kql     = <<-KQL
        customMetrics
        | where name == "agente.peticiones"
        | summarize peticiones = sum(value) by tipo = tostring(customDimensions.tipo)
      KQL
    },
    {
      titulo  = "Tiempo medio de respuesta (s), por hora"
      grafico = "timechart"
      kql     = <<-KQL
        customMetrics
        | where name == "agente.tiempo_respuesta"
        | summarize media_s = sum(value) / sum(valueCount) by bin(timestamp, 1h)
      KQL
    },
    {
      titulo  = "Coste estimado del modelo (USD), por día"
      grafico = "barchart"
      kql     = <<-KQL
        customMetrics
        | where name == "agente.coste_usd"
        | summarize coste_usd = sum(value) by bin(timestamp, 1d)
      KQL
    },
    {
      titulo  = "Tokens de entrada y salida"
      grafico = "piechart"
      kql     = <<-KQL
        customMetrics
        | where name == "agente.tokens"
        | summarize tokens = sum(value) by direccion = tostring(customDimensions.direccion)
      KQL
    },
    {
      titulo  = "Llamadas a las agencias y al modelo"
      grafico = "table"
      kql     = <<-KQL
        dependencies
        | where cloud_RoleName == "agente" and target !startswith "settings.sdk.monitor"
        | where type == "HTTP"
        | summarize llamadas = count(), media_ms = round(avg(duration), 0), fallos = countif(success == false) by target
        | order by llamadas desc
      KQL
    },
    {
      titulo  = "Agencias sin respuesta"
      grafico = "table"
      kql     = <<-KQL
        customMetrics
        | where name == "agente.agencias_sin_respuesta"
        | summarize veces = sum(value) by agencia = tostring(customDimensions.agencia)
      KQL
    },
    {
      titulo  = "Recomendaciones verificadas por el código (¿es la mejor?)"
      grafico = "piechart"
      kql     = <<-KQL
        customMetrics
        | where name == "agente.recomendaciones"
        | summarize recomendaciones = sum(value) by es_la_mejor = tostring(customDimensions.es_la_mejor)
      KQL
    },
    {
      titulo  = "Peticiones y errores del agente, por hora"
      grafico = "timechart"
      kql     = <<-KQL
        requests
        | where cloud_RoleName == "agente"
        | summarize peticiones = count(), errores_5xx = countif(toint(resultCode) >= 500) by bin(timestamp, 1h)
      KQL
    },
  ]
}

# El nombre de un workbook tiene que ser un GUID
resource "random_uuid" "panel" {}

resource "azurerm_application_insights_workbook" "panel" {
  name                = random_uuid.panel.result
  resource_group_name = azurerm_resource_group.rg.name
  location            = azurerm_resource_group.rg.location
  display_name        = "Agente comparador de ofertas"
  source_id           = lower(azurerm_application_insights.appi.id)
  category            = "workbook"
  tags                = local.etiquetas

  data_json = jsonencode({
    version = "Notebook/1.0"
    items = concat(
      [
        {
          type = 1
          name = "titulo"
          content = {
            json = "## Agente comparador de ofertas\nUso, coste, tiempos y calidad de las respuestas del agente desplegado."
          }
        },
        {
          type = 9
          name = "parametros"
          content = {
            version = "KqlParameterItem/1.0"
            parameters = [{
              id         = "c0ffee00-0000-4000-8000-000000000001"
              version    = "KqlParameterItem/1.0"
              name       = "Periodo"
              label      = "Periodo"
              type       = 4
              isRequired = true
              value      = { durationMs = 86400000 }
              typeSettings = {
                selectableValues = [
                  { durationMs = 3600000 },
                  { durationMs = 86400000 },
                  { durationMs = 604800000 },
                  { durationMs = 2592000000 },
                ]
              }
            }]
            style        = "pills"
            queryType    = 0
            resourceType = "microsoft.insights/components"
          }
        },
      ],
      [
        for i, c in local.consultas_panel : {
          type = 3
          name = "consulta-${i}"
          content = {
            version                  = "KqlItem/1.0"
            title                    = c.titulo
            query                    = c.kql
            size                     = 0
            timeContextFromParameter = "Periodo"
            queryType                = 0
            resourceType             = "microsoft.insights/components"
            visualization            = c.grafico
          }
          customWidth = "50"
        }
      ]
    )
    fallbackResourceIds = [azurerm_application_insights.appi.id]
  })
}

# --- Alertas: avisan por correo ---

resource "azurerm_monitor_action_group" "correo" {
  name                = "ag-${var.prefijo}"
  resource_group_name = azurerm_resource_group.rg.name
  short_name          = "agenteofer" # máximo 12 caracteres: aparece en el SMS o correo
  tags                = local.etiquetas

  email_receiver {
    name                    = "desarrollador"
    email_address           = var.email_alertas
    use_common_alert_schema = true
  }
}

locals {
  # Cada alerta se evalúa cada 15 minutos sobre los últimos 15 (cuanto menor la frecuencia, más cara)
  alertas = {
    errores = {
      nombre      = "Errores 5xx del agente"
      descripcion = "El agente ha devuelto al menos un error 5xx (por ejemplo, Azure OpenAI no disponible)."
      severidad   = 1
      kql         = "requests | where cloud_RoleName == \"agente\" and toint(resultCode) >= 500"
      agregacion  = "Count"
      columna     = null
      umbral      = 0
      operador    = "GreaterThan"
    }
    tiempo = {
      nombre      = "Tiempo de respuesta alto"
      descripcion = "El tiempo medio de respuesta de /chat supera los 30 segundos."
      severidad   = 2
      kql         = "customMetrics | where name == \"agente.tiempo_respuesta\" | extend media_s = value / valueCount"
      agregacion  = "Average"
      columna     = "media_s"
      umbral      = 30
      operador    = "GreaterThan"
    }
    agencias = {
      nombre      = "Agencias sin respuesta"
      descripcion = "Alguna agencia no ha respondido 3 veces o más (incluido el reintento)."
      severidad   = 2
      kql         = "customMetrics | where name == \"agente.agencias_sin_respuesta\""
      agregacion  = "Total"
      columna     = "value"
      umbral      = 3
      operador    = "GreaterThanOrEqual"
    }
  }
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "alerta" {
  for_each = local.alertas

  name                    = "alerta-${each.key}-${var.prefijo}"
  display_name            = each.value.nombre
  description             = each.value.descripcion
  resource_group_name     = azurerm_resource_group.rg.name
  location                = azurerm_resource_group.rg.location
  scopes                  = [azurerm_application_insights.appi.id]
  severity                = each.value.severidad
  evaluation_frequency    = "PT15M"
  window_duration         = "PT15M"
  enabled                 = true
  auto_mitigation_enabled = true # se cierra sola cuando deja de cumplirse
  skip_query_validation   = true # puede no haber datos todavía de alguna métrica
  tags                    = local.etiquetas

  criteria {
    query                   = each.value.kql
    time_aggregation_method = each.value.agregacion
    metric_measure_column   = each.value.columna
    threshold               = each.value.umbral
    operator                = each.value.operador

    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  action {
    action_groups = [azurerm_monitor_action_group.correo.id]
  }
}
