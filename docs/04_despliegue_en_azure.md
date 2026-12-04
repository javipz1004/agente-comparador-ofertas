# AgenteComparadorDeOfertas – Despliegue en Azure

23 a 25 de noviembre de 2026

## Resumen

Los cuatro servicios (las tres agencias y el agente) están desplegados en **Azure Container Apps** y funcionan de principio a fin: el agente responde en su URL pública, consulta a las agencias por la red interna del entorno y usa Azure OpenAI con sus secretos.

- Infraestructura descrita en código con **Terraform** (`infra/terraform`).
- Imágenes construidas **en Azure** con `az acr build` (no hace falta Docker en el ordenador) y guardadas en un **Azure Container Registry** propio.
- Versiones desplegadas a mano: 1 (primera), 2 (prompt v8), 3 (reintento ante agencias que no responden) y 4 (Application Insights). Desde la 99, las despliega el **pipeline de Azure DevOps** (la etiqueta es el número de ejecución).
- Estado de Terraform en un storage de Azure, con bloqueo y versionado.
- **Application Insights**: peticiones, llamadas a las agencias y al modelo, logs y métricas propias (tokens, coste, tiempo).
- **Interfaz de chat** en Streamlit, en local, contra el agente de Azure.
- **Pipeline de Azure DevOps** (`azure-pipelines.yml`): en cada push a `develop` o `main` prueba, construye, evalúa con el modelo real y despliega; si solo cambia la infraestructura, se salta las etapas de código.
- **Panel y alertas** de Application Insights, con Terraform.
- Fases del plan cubiertas: **0 (accesos)**, **1 (contenedores en local con Rancher Desktop)**, **2 (Terraform)**, **3 (primer despliegue)**, **4 (pipeline)**, **5 (monitorización: telemetría, panel y alertas)** y **6 (interfaz)**. Todas las fases están hechas.

| Dato | Valor |
| --- | --- |
| Suscripción | Una suscripción de Azure propia |
| Región | Sweden Central |
| Grupo de recursos | `rg-agente-ofertas` |
| Container Registry | `acragenteofertas<sufijo>` |
| URL del agente | `https://agente.<entorno>.swedencentral.azurecontainerapps.io` |
| Imágenes desplegadas | etiqueta del número de ejecución del pipeline (las anteriores se conservan para volver atrás) |
| Pipeline | `agente-ofertas` en Azure DevOps |
| Application Insights | `appi-agente-ofertas` |
| Estado de Terraform | `rg-agente-tfstate` / `sttfstateagente<sufijo>` / contenedor `tfstate` |

## Arquitectura

```
Internet ──HTTPS + X-API-Key──→ [agente]  (ingress externo, URL pública)
                                   │
                ┌──────────────────┼───────────────────┐   red interna del entorno
                ▼                  ▼                   ▼   (http://<nombre>)
            [viajaya]         [travelplus]        [mundotour]   (ingress interno)

Las 4 apps:  identidad administrada + rol AcrPull ──→ descargan su imagen del ACR
             logs ──→ Log Analytics
El agente:   trazas, dependencias y métricas ──→ Application Insights (sobre el mismo Log Analytics)
En local:    interfaz Streamlit (localhost:8501) ──HTTPS + X-API-Key──→ agente
             todo en el grupo de recursos rg-agente-ofertas
```

### Recursos creados (17)

| Recurso de Terraform | Qué es | Para qué |
| --- | --- | --- |
| `random_string.sufijo` | 5 caracteres aleatorios | Nombre único del ACR en todo Azure. Solo existe en el estado de Terraform |
| `azurerm_resource_group.rg` | Grupo de recursos `rg-agente-ofertas` | Contenedor de todo; borrarlo lo elimina todo |
| `azurerm_log_analytics_workspace.logs` | Espacio de Log Analytics | Logs de los 4 contenedores |
| `azurerm_application_insights.appi` | Application Insights `appi-agente-ofertas`, basado en el Log Analytics | Telemetría del agente (ver «Monitorización») |
| `azurerm_application_insights_workbook.panel` (+ `random_uuid.panel`) | Panel «Agente comparador de ofertas» | 8 gráficos (ver «Monitorización») |
| `azurerm_monitor_action_group.correo` | Grupo de acciones con el correo del desarrollador | Destino de las alertas |
| `azurerm_monitor_scheduled_query_rules_alert_v2.alerta` (×3) | Alertas de errores 5xx, tiempo alto y agencias sin respuesta | Aviso por correo (ver «Monitorización») |
| `azurerm_container_registry.acr` | ACR Basic, sin usuario administrador | Almacén privado de las imágenes |
| `azurerm_user_assigned_identity.apps` | Identidad administrada | Las apps se identifican ante el ACR sin contraseñas |
| `azurerm_role_assignment.acr_pull` | Rol AcrPull sobre el ACR | Esa identidad solo puede descargar imágenes de ese registro |
| `azurerm_container_app_environment.entorno` | Entorno de Container Apps (perfil Consumption) | Red interna compartida por las 4 apps y envío de logs |
| `azurerm_container_app.agencia` (×3) | ViajaYa, TravelPlus y MundoTour | Ingress interno: no accesibles desde Internet |
| `azurerm_container_app.agente` | El agente | Ingress externo, secretos y URLs de las agencias |

Configuración común de las apps: escala a cero (`min_replicas = 0`), revisión única, puerto 8000. Agencias: 0,25 vCPU y 0,5 GiB; agente: 0,5 vCPU y 1 GiB, hasta 2 réplicas.

## Archivos nuevos

| Archivo | Contenido |
| --- | --- |
| `agencias/<agencia>/Dockerfile` (×3) | Imagen de cada agencia. Se construye desde `agencias/` para poder copiar e instalar `mercado_comun` |
| `agente/Dockerfile` | Imagen del agente. La configuración llega por variables de entorno |
| `agencias/.dockerignore`, `agente/.dockerignore` | Excluyen de las imágenes el `.env`, `.venv`, cachés, tests y la evaluación |
| `docker-compose.yml` | Los 4 servicios en local, conectados por su nombre como en Azure |
| `infra/terraform/versions.tf` | Providers (`azurerm` 4.x y `random`) y estado (de momento, local) |
| `infra/terraform/variables.tf` | Región, prefijo, etiqueta de imagen y secretos (marcados como `sensitive`) |
| `infra/terraform/main.tf` | Todos los recursos, comentados |
| `infra/terraform/outputs.tf` | URL del agente, nombre del ACR y grupo de recursos |
| `infra/terraform/.terraform.lock.hcl` | Versiones exactas de los providers (se sube a git) |
| `infra/scripts/construir_imagenes.ps1` | Construye las 4 imágenes en Azure y las sube al ACR |
| `infra/terraform/monitorizacion.tf` | Panel (workbook) y alertas |
| `azure-pipelines.yml` | Pipeline de Azure DevOps |
| `agente/app/core/telemetria.py` | Activa Application Insights si existe la connection string y registra las métricas de cada respuesta |
| `agente/app/repositories/agencias_repository.py` (cambio) | Un reintento si una agencia no responde |
| `interfaz/app.py`, `requirements.txt`, `.env.example` | Interfaz de chat en Streamlit |
| Tests nuevos | `test_agencias_repository.py` (5, reintentos) y `test_telemetria.py` (2, métricas): 67 tests del agente en total |

Las imágenes usan `python:3.13-slim`, se ejecutan con un usuario sin permisos de root y arrancan con `uvicorn app.main:app --host 0.0.0.0 --port 8000`.

## Decisiones

| Decisión | Motivo |
| --- | --- |
| Construir las imágenes del despliegue en Azure (`az acr build`) | No depende de tener contenedores en el ordenador; solo necesita Azure CLI |
| En local, Rancher Desktop con el motor containerd (`nerdctl`) | Alternativa gratuita a Docker Desktop. `nerdctl compose` usa el mismo `docker-compose.yml` |
| Primer `apply` con una imagen pública de prueba | Una Container App necesita una imagen existente al crearse, pero el ACR se crea en ese mismo `apply` y está vacío. La variable `imagen_tag` vacía usa `mcr.microsoft.com/k8se/quickstart` (puerto 80); con valor, las imágenes del ACR (puerto 8000) |
| Todos los cambios de las apps con Terraform, no con `az containerapp update` | Si se cambia fuera de Terraform, su estado no lo sabe y el siguiente `apply` lo deshace |
| Identidad administrada con AcrPull y ACR sin usuario administrador | Ninguna contraseña para descargar imágenes; permiso mínimo (solo descargar) |
| Agencias con ingress interno | Solo el agente es accesible desde Internet |
| `allow_insecure_connections = true` en las agencias | El agente las llama por `http://<nombre>`; sin esto Azure responde con una redirección a https que `httpx` no sigue. El tráfico no sale del entorno |
| Secretos de Container Apps para la clave de Azure OpenAI y la API key del agente | Cifrados, ocultos en el portal y fuera de la definición de la app; el contenedor los recibe como variables de entorno |
| Secretos pasados a Terraform como variables de entorno `TF_VAR_...` leídas del `.env` | No quedan escritos en ningún archivo ni en el historial de la terminal |
| `TIMEOUT_AGENCIAS_S = 15` en Azure (5 en local) | Margen para que una agencia escalada a cero arranque |
| Estado de Terraform en un storage aparte (`rg-agente-tfstate` / `sttfstateagente<sufijo>`, contenedor `tfstate`) | Lo comparten el desarrollador y el pipeline, con bloqueo para que dos `apply` no se pisen y versionado para recuperarlo. Va en otro grupo de recursos para que un `destroy` del proyecto no lo borre. Se creó a mano (Terraform lo necesita antes de crear nada) y se migró el 24/11 con `terraform init -migrate-state`; después se borraron las copias locales, que contenían los secretos |
| Telemetría activada solo si existe `APPLICATIONINSIGHTS_CONNECTION_STRING` | El mismo código funciona en local y en los tests sin enviar nada; en Azure, Terraform pasa la connection string como secreto |
| Application Insights sobre el mismo Log Analytics | Logs de los contenedores y telemetría en un solo sitio, con una sola retención y coste |
| Reintento en el agente en lugar de agencias siempre encendidas | Mantiene la escala a cero (sin coste fijo); la primera petición tras un rato sin uso tarda más, pero no falla |
| `resource_provider_registrations = "none"` en el provider | Los 4 proveedores necesarios se registran una vez a mano; así el `plan` no intenta registrar todos los de la suscripción |

## Pasos seguidos (23/11)

1. **Instalar Terraform**: `winget install --id Hashicorp.Terraform -e` y abrir una terminal nueva.
2. **Preparar Azure**:
   ```powershell
   az config set core.enable_broker_on_windows=false   # ver problemas, punto 1
   az login
   az account set --subscription "<tu-suscripcion>"
   $env:ARM_SUBSCRIPTION_ID = az account show --query id -o tsv
   az provider register --namespace Microsoft.App
   az provider register --namespace Microsoft.ContainerRegistry
   az provider register --namespace Microsoft.OperationalInsights
   az provider register --namespace Microsoft.ManagedIdentity
   ```
3. **Pasar los secretos a Terraform** desde el `.env`, solo para la sesión de la terminal:
   ```powershell
   Get-Content agente\.env | ForEach-Object { if ($_ -match '^(OPENAI_ENDPOINT|OPENAI_API_KEY|API_KEY_AGENTE)=(.*)$') { Set-Item "env:TF_VAR_$($matches[1].ToLower())" $matches[2].Trim() } }
   ```
4. **Fase 2, crear la infraestructura** (imagen de prueba): `terraform init`, `terraform plan` (11 to add) y `terraform apply`. Tardó unos 3 minutos, casi todo el entorno. La URL mostraba la página de prueba de Microsoft.
5. **Fase 3, imágenes propias**: `.\infra\scripts\construir_imagenes.ps1 -Acr acragenteofertas<sufijo> -Tag 1` (unos 40 s por imagen).
6. **Apuntar las apps a esas imágenes**: `terraform -chdir=infra\terraform apply -var="imagen_tag=1"` (0 to add, 4 to change: imagen y puerto).
7. **Probar** (ver más abajo).
8. **Segundo despliegue** con el prompt v8: mismas órdenes con `-Tag 2` e `imagen_tag=2`. Unos 5 minutos en total.

Para cada cambio de código, el proceso es siempre el mismo: construir con una etiqueta nueva y `apply` con esa etiqueta. Para volver atrás: `apply` con la etiqueta anterior.

Cambios del 24/11, con el mismo proceso (construir con una etiqueta nueva y `apply`):

1. **Estado remoto**: storage creado a mano (`az storage account create`, sin acceso público, con versionado y contenedor `tfstate`), bloque `backend "azurerm"` en `versions.tf`, `terraform init -migrate-state` y `plan` sin cambios. Copias locales borradas.
2. **Versión 3**: reintento ante agencias que no responden.
3. **Versión 4**: Application Insights (`az provider register --namespace Microsoft.Insights` una vez; el `apply` añade 1 recurso y cambia las 4 apps).
4. **Fase 1, contenedores en local**: WSL 2 (`wsl --install` con permisos de administrador) y reinicio; Rancher Desktop instalado «solo para el usuario» (sin administrador), sin Kubernetes y con el motor **containerd**; `nerdctl compose up --build` levanta los 4 servicios y el agente responde en `http://localhost:8000` usando las 3 agencias.

## Preparación del pipeline (fase 0)

Comprobado y preparado el 24/11 en Azure DevOps, sin necesidad de pedir permisos:

| Elemento | Estado |
| --- | --- |
| Service connection `sc-agente-ofertas` | Creada con **identidad administrada** (`id-pipeline-agente`, en `rg-agente-tfstate`) y federación: sin contraseñas ni secretos. Así no hace falta crear una aplicación (app registration) en Entra ID |
| Permisos de la identidad | **Contributor** sobre `rg-agente-ofertas` (ACR y apps) y sobre `rg-agente-tfstate` (estado de Terraform). Nada más de la suscripción |
| Variable group `agente-ofertas` | `ACR_NOMBRE`, `OPENAI_ENDPOINT`, `EMAIL_ALERTAS` y, como secretos, `OPENAI_API_KEY` y `API_KEY_AGENTE` |
| Permiso para crear pipelines | Comprobado |
| Parallel jobs | 1 de Microsoft (free tier, 1.800 min/mes): un pipeline puede quedar en cola si hay otros en marcha |

La identidad del pipeline va en `rg-agente-tfstate` y no en el grupo del proyecto para que un `terraform destroy` no la borre.

## Pipeline (Azure DevOps)

`azure-pipelines.yml`, en la raíz. Se lanza solo en cada push a `develop` o `main` (no si el cambio es solo de `docs/`, `interfaz/` o el `README.md`) y también a mano.

```
Cambios ──→ Test ──→ Build ──→ Evaluate ──→ Deploy
             └── solo si cambia el código ──┘    └─ siempre que nada haya fallado
```

| Etapa | Qué hace | Cuándo |
| --- | --- | --- |
| Cambios | Compara el commit con el anterior: ¿toca `agente/`, `agencias/` o las dependencias? Los `.md` no cuentan como código | Siempre |
| Test | `ruff` y `pytest` de las agencias, el mercado común y el agente; publica los resultados (pestaña Tests) | Si cambia el código |
| Build | Las 4 imágenes en el ACR con `construir_imagenes.ps1` y la etiqueta del número de ejecución | Si cambia el código |
| Evaluate | Los 49 casos con el modelo real (`--umbral 0.9`): si acierta menos del 90 %, no se despliega. Guarda los resultados como artefacto | Si cambia el código |
| Deploy | Instala Terraform, `plan` y `apply` (con las imágenes nuevas o, si solo cambia la infraestructura, con las ya desplegadas) y comprueba `/health` | Siempre que nada haya fallado |

Decisiones:

| Decisión | Motivo |
| --- | --- |
| Test, Build y Evaluate solo si cambia el código | Un cambio de Terraform no puede romper el código Python: repetir tests y evaluación no aporta nada, y la evaluación cuesta dinero y unos 7 minutos |
| Build antes que Evaluate | Lo barato primero: si las imágenes no se construyen, no se gasta en la evaluación |
| Terraform entra en Azure por OIDC con la identidad de la service connection | Sin contraseñas ni secretos de Azure en el pipeline |
| Secretos del variable group pasados explícitamente (`env:`) | Azure DevOps no los expone a los scripts de otra forma y los oculta en los logs |
| Etiqueta de imagen = número de ejecución | Cada despliegue es trazable a una ejecución y a un commit; para volver atrás, se redespliega una etiqueta anterior |

Ajuste (25/11): al principio, cambiar `agente/evaluacion/LEEME.md` lanzaba el pipeline completo, porque la detección miraba solo la carpeta; ahora ignora los `.md`.

Limitaciones: `develop` y `main` despliegan en el mismo entorno (en un proyecto real, `develop` iría a un entorno de pruebas y `main` a producción, cada uno con su grupo de recursos y su estado). Y se compara con el commit anterior: con merges `--no-ff` (feature → develop) el commit de merge incluye todos los cambios de la rama; si se suben varios commits directos a la vez, solo cuenta el último.

Ejecuciones:

| Ejecución | Cómo | Resultado |
| --- | --- | --- |
| 99 (25/11) | A mano, rama `feature/agencias-y-agente` | Todo en verde a la primera, ~12,5 min (Test 37 s, Build 3 min 27 s, Evaluate 6 min 45 s, Deploy 1 min 51 s). Evaluación del prompt v8: **48/49 (98 %)** |
| 100 (25/11) | Automática, por el merge a `develop` («Individual CI») | Pipeline completo en verde, ~14 min, 100 % de tests. Imágenes con etiqueta `100` |
| 101 (25/11) | Automática; cambio solo de infraestructura (etiqueta `entorno = "formacion"` en `main.tf`) | `¿Cambia el código? false`: Test, Build y Evaluate saltadas («Skipped due to conditions»). Deploy reutiliza las imágenes desplegadas (`Etiqueta de las imágenes: 100`) y solo cambia las etiquetas: `0 added, 15 changed, 0 destroyed` |

## Monitorización (Application Insights)

`agente/app/core/telemetria.py` se activa solo si existe `APPLICATIONINSIGHTS_CONNECTION_STRING`. En Azure la pasa Terraform como secreto de la app; en local y en los tests no existe y no se envía nada. Usa la distribución de OpenTelemetry de Azure (`azure-monitor-opentelemetry`) e instrumenta httpx para ver las llamadas salientes. `OTEL_SERVICE_NAME=agente` da nombre al servicio en el mapa.

| Qué se ve | Dónde | Ejemplo |
| --- | --- | --- |
| Peticiones a la API | `requests` | Cada `POST /chat` con su duración y código |
| Llamadas a las agencias y a Azure OpenAI | `dependencies`, Application map | `travelplus`, `viajaya`, `mundotour` y el endpoint del modelo |
| Logs | `traces` | El JSON de cada `/chat`, avisos de reintentos y de agencias sin respuesta |
| Métricas propias | `customMetrics` | `agente.peticiones`, `agente.tokens`, `agente.coste_usd`, `agente.tiempo_respuesta`, `agente.llamadas_modelo`, `agente.agencias_sin_respuesta`, `agente.recomendaciones` (con `es_la_mejor`) |

Primera medición (24/11, 7 peticiones desde la interfaz):

| Dato | Valor |
| --- | --- |
| Llamada a Azure OpenAI | 3,6 s de media (12 llamadas, unas 2 por petición) |
| Llamada a una agencia | 30-70 ms |
| `POST /chat` completo | 6,4 s de media |
| Tokens y coste | ~52.000 tokens, 0,019 $ en total (~0,003 $ por petición) |
| Agencias sin respuesta | Ninguna |

Conclusión: casi todo el tiempo de respuesta es el modelo; para acelerar el agente habría que actuar sobre el modelo (menos llamadas o menos razonamiento), no sobre las agencias.

Consultas útiles (Application Insights → Logs):

```kusto
customMetrics | where name startswith "agente." | summarize total = sum(value) by name
dependencies | where cloud_RoleName == "agente" | summarize llamadas = count(), media_ms = avg(duration) by target
customMetrics | where name == "agente.tiempo_respuesta" | summarize media_s = avg(value), p95_s = percentile(value, 95)
```

`sum` solo tiene sentido en los contadores (peticiones, tokens, coste); para el tiempo, la media o el percentil 95. `settings.sdk.monitor.azure.com` en las dependencias es el propio exportador consultando su configuración.

### Panel y alertas

Definidos en `infra/terraform/monitorizacion.tf`.

- **Panel** «Agente comparador de ofertas» (Application Insights → Workbooks), con selector de periodo: peticiones por tipo, tiempo medio por hora, coste por día, tokens de entrada y salida, llamadas a las agencias y al modelo, agencias sin respuesta, recomendaciones verificadas y errores 5xx por hora.
- **Alertas por correo** (grupo de acciones `ag-agente-ofertas`, correo en `EMAIL_ALERTAS`), evaluadas cada 15 minutos sobre los últimos 15 y con cierre automático: errores 5xx del agente (severidad 1), tiempo medio de respuesta mayor de 30 s (severidad 2) y alguna agencia sin respuesta 3 veces o más (severidad 2). Coste: 1-1,5 $ al mes las tres.

## Interfaz de chat

`interfaz/app.py` (Streamlit) se ejecuta en local y llama a `POST /chat` del agente desplegado con la API key en la cabecera `X-API-Key`, leída de `interfaz/.env` (fuera de git). Quien la usa no inicia sesión; publicarla para otros usuarios requeriría Entra ID (Easy Auth). Muestra la respuesta, una tabla con las ofertas, la verificación de la recomendación, las agencias sin respuesta y el uso de cada respuesta, y el coste acumulado de la conversación. La conversación vive en la sesión del navegador y se reenvía en cada mensaje: el agente sigue sin estado.

Probada contra Azure el 24/11: búsqueda con todo escalado a cero (34,5 s, las 3 agencias responden gracias al reintento), detalle de la segunda oferta (4 s, sin ofrecer reservar) y cambio de destino con aclaración del agente ante una petición ambigua.

## Pruebas en Azure

| Prueba | Resultado |
| --- | --- |
| `GET /health` | OK |
| Búsqueda: "Madrid a Roma del 10 al 15 de marzo de 2027, somos 2, menos de 600 euros" | Recomendación correcta (TravelPlus, 238 €), `es_la_mejor: true` entre 22 ofertas, las 3 agencias responden, 9 s, 0,0027 $ |
| Seguimiento con historial: "¿Y la segunda?" | Usa `detalle_oferta` y devuelve equipaje y cancelación de TravelPlus por la red interna, 3,7 s |
| Seguimiento tras 10 minutos sin uso (23/11) | TravelPlus no respondió a tiempo (arranque en frío, ver problemas, punto 5). El agente lo dijo sin inventar datos |
| Primera petición con todo escalado a cero, con el reintento (24/11) | 34,5 s; las 3 agencias responden |

## Problemas encontrados y solución

| # | Problema | Causa | Solución |
| --- | --- | --- | --- |
| 1 | `terraform plan`: `AADSTS9002341: User is required to permit SSO` | En Windows, Azure CLI usa el gestor de cuentas del sistema (WAM), que pide una confirmación que Terraform no puede mostrar | `az logout`, `az config set core.enable_broker_on_windows=false` y `az login` en el navegador |
| 2 | `terraform plan` se quedaba esperando varios minutos | El provider `azurerm` 4.x intenta registrar todos los proveedores de la suscripción | `resource_provider_registrations = "none"` (los necesarios ya estaban registrados a mano) |
| 3 | El segundo `apply` quería cambiar 5 recursos en lugar de 4 y quitar el perfil `Consumption` | Azure crea el entorno con ese perfil por defecto y el código no lo declaraba | Declarar `workload_profile` en el entorno y `workload_profile_name = "Consumption"` en las apps |
| 4 | `ImÃ¡genes` en la salida del script | PowerShell 5 lee los `.ps1` sin BOM con otra codificación | Script sin tildes |
| 5 | Detalle de TravelPlus sin respuesta tras 10 minutos sin uso | Arranque en frío: la app estaba a cero réplicas y tardó más de 15 s en arrancar. Repetido con la app despierta: 3,7 s | **Reintento en el agente** (24/11): si una agencia no responde (timeout, conexión o 502/503/504), se repite la petición una vez; para entonces la agencia ya ha arrancado. Se descartó dejar las agencias siempre encendidas (`min_replicas = 1`, ~10-15 $ al mes) para mantener la escala a cero. 5 tests nuevos (`test_agencias_repository.py`) |
| 6 | Tras copiar el zip, `git status` mostraba todos los archivos como modificados | Saltos de línea (LF en el zip, CRLF en Windows) | `git restore` de los archivos sin cambios reales |
| 7 | El modelo ofrecía "¿Quieres que la reserve?" | Nada en el prompt le decía que no puede reservar | **Prompt v8**: no puede reservar ni pagar; si el usuario quiere reservar, que lo haga en la agencia |
| 8 | Service connection automática: «Insufficient privileges… to create a Microsoft Entra Application» | El usuario no tiene permisos para crear app registrations en Entra ID | Service connection con identidad administrada creada por el usuario (Owner de la suscripción) y credencial federada |

## Seguridad

- El `.env` no entra en las imágenes (`.dockerignore`) ni en git (`.gitignore`).
- La API key protege `POST /chat`; `/health` queda abierto para las comprobaciones de Container Apps.
- **El estado de Terraform guarda los secretos en claro.** Está en un storage sin acceso público y con versionado; las copias locales se borraron tras la migración.
- Las claves de local y de Azure son, de momento, las mismas; conviene separarlas.

## Coste

Las apps escalan a cero: sin peticiones no hay réplicas. El ACR Basic cuesta unos 5 $ al mes; Log Analytics y Application Insights cobran por lo registrado (céntimos con este volumen), y el storage del estado, céntimos. Cada conversación cuesta unos 0,003 $ de modelo (medido con Application Insights).

## Pendiente

- Entornos separados para `develop` (pruebas) y `main` (producción), o desplegar solo desde `main`.
- Mejoras menores detectadas: rellenar `agencias_sin_respuesta` también cuando falla el detalle; traducir en la normalización los textos de TravelPlus que llegan en inglés ("Personal item only", "Non-refundable"); claves distintas para local y Azure.
