# AgenteComparadorDeOfertas

Agente de IA que recibe una petición en lenguaje natural, consulta tres agencias
simuladas, compara sus ofertas y recomienda la mejor. Se despliega en Azure Container Apps.

## Documentación

- `docs/00_guia_de_lo_realizado.md`: qué está hecho, paso a paso, y qué falta.
- `docs/01_agencias_simuladas.md`: memoria de las agencias simuladas.
- `docs/02_evaluacion_y_correcciones.md`: evaluación del agente, elección del modelo y correcciones.
- `docs/03_orquestacion.md`: cómo se orquestan las APIs a nivel de código.
- `docs/04_despliegue_en_azure.md`: despliegue en Azure Container Apps con Terraform.

## Estructura

| Carpeta | Contenido | Estado |
|---|---|---|
| `agencias/viajaya`, `agencias/travelplus`, `agencias/mundotour` | APIs FastAPI de las agencias simuladas: `GET /ofertas`, `GET /ofertas/{id}`, `GET /health` | Hecho |
| `agente/app` | API del agente: `POST /chat`, `GET /health`, bucle del agente, herramientas, normalización, prompts | Hecho |
| `agente/tests` | Tests del agente (normalización, búsqueda, endpoint con el modelo simulado) | Hecho |
| `agente/evaluacion` | Preguntas de prueba y script de evaluación | Hecho |
| `infra` | Terraform de la infraestructura en Azure y script para construir las imágenes | Hecho (desplegado) |
| `interfaz` | Interfaz de chat en Streamlit para probar el agente | Hecho |

## Estructura de cada API

```
app/
├── main.py            crea la app FastAPI e incluye los routers
├── core/config.py     configuración
├── routers/           endpoints HTTP (reciben la petición y llaman al servicio)
├── schemas/           modelos Pydantic de entrada y salida
├── services/          lógica de negocio y validaciones
└── repositories/      acceso a los datos
tests/
```

## Preparar el entorno (una vez)

Desde la raíz del proyecto, un solo `.venv` para todo:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -r agencias\viajaya\requirements.txt -r agente\requirements.txt
```

`requirements-dev.txt` instala pytest, ruff y el paquete compartido `agencias/mercado_comun` (el mercado simulado
que usan las tres agencias; cada agencia sigue siendo una API independiente).

## Probar una agencia en local

```powershell
cd agencias\viajaya
pytest
uvicorn app.main:app --port 8001
```

Puertos: ViajaYa 8001, TravelPlus 8002, MundoTour 8003. Documentación en `http://localhost:<puerto>/docs`.

## Probar el agente en local

1. Arranca las tres agencias (puertos 8001, 8002 y 8003), cada una en su terminal.
2. En `agente`, copia `.env.example` como `.env` y rellena el endpoint, la clave y el deployment de Azure OpenAI, y una `API_KEY_AGENTE` propia
   (genérala con `python -c "import secrets; print(secrets.token_urlsafe(32))"`).
3. Instala y arranca:

```powershell
cd agente
pytest
uvicorn app.main:app --port 8000 --reload
```

4. Abre `http://localhost:8000/docs`, pulsa **Authorize**, pega tu `API_KEY_AGENTE` y prueba `POST /chat` con
   `{"mensaje": "Quiero ir de Madrid a Roma del 10 al 14 de marzo de 2027, somos 2, máximo 500 euros"}`.
5. Para seguir la conversación, copia el campo `historial` de la respuesta tal cual en la siguiente petición:
   `{"mensaje": "¿La segunda incluye maleta?", "historial": [ ...lo que devolvió la respuesta anterior... ]}`.
   El agente solo tiene en cuenta los 20 mensajes más recientes.

## Interfaz de chat (Streamlit)

Una interfaz en local para probar el agente sin Swagger. Llama a `POST /chat` del agente en Azure (o en local) con la API key.

```powershell
pip install -r interfaz/requirements.txt      # con el .venv activo, una vez
Copy-Item interfaz\.env.example interfaz\.env   # y rellena URL_AGENTE y API_KEY_AGENTE
streamlit run interfaz/app.py                 # se abre http://localhost:8501
```

Muestra la conversación, una tabla con las ofertas, la verificación de la recomendación, las agencias que no han respondido y el uso de cada respuesta (tiempo, tokens y coste). La conversación vive en la sesión del navegador: el agente no tiene estado y recibe el historial en cada petición.

## Configuración

El agente lee su configuración con pydantic-settings (`agente/app/core/config.py`): clase `Settings` y
función `get_settings()` con `lru_cache`. Al arrancar valida las variables y, si falta una obligatoria
(`OPENAI_ENDPOINT`, `OPENAI_API_KEY`, `API_KEY_AGENTE`), no arranca y dice cuál falta.

Opcionales: `REINTENTOS_AGENCIAS` (1 por defecto) y `APPLICATIONINSIGHTS_CONNECTION_STRING` (si existe, envía
trazas, logs y métricas a Application Insights; en Azure la pone Terraform).

## Contenedores en local (Rancher Desktop)

Los 4 servicios en contenedores, conectados por su nombre como en Azure. Aquí se usa **Rancher Desktop**
con el motor **containerd** (alternativa gratuita a Docker Desktop). Requiere WSL 2. El comando es `nerdctl`, equivalente a `docker`:

```powershell
nerdctl compose up --build     # agente en http://localhost:8000/docs, agencias en 8001-8003
nerdctl compose down           # parar y borrar los contenedores
```

## Despliegue en Azure

**Automático:** el pipeline `azure-pipelines.yml` (Azure DevOps) se lanza en cada push a `develop` o `main`:
prueba, construye las imágenes, evalúa con el modelo real y despliega con Terraform. Si solo cambia la
infraestructura, se salta las etapas de código.

**A mano:** Terraform en `infra/terraform` y script de imágenes en `infra/scripts`. Paso a paso, decisiones, problemas y
monitorización en `docs/04_despliegue_en_azure.md`. Para desplegar una versión nueva:

```powershell
.\infra\scripts\construir_imagenes.ps1 -Acr <acr> -Tag <n>
terraform -chdir=infra\terraform apply -var="imagen_tag=<n>"
```

## Seguridad

`POST /chat` exige la cabecera `X-API-Key` con el valor de `API_KEY_AGENTE` (si no, responde 401).
`GET /health` no la pide. La clave nunca se escribe en el código: en local va en el `.env`, en Azure como
secreto de la Container App y en el pipeline en un grupo de variables marcada como secreta.

## Cómo comprobar que el agente ha elegido la mejor oferta

Cada recomendación trae un campo `verificacion`, calculado por el código y no por el modelo:

- `criterio`: cómo dice el modelo que ha elegido (`mas_barata`, `mas_barata_directa` u `otro`).
- `oferta_referencia_id`: la mejor según ese criterio, calculada en Python entre todas las ofertas exactas
  dentro del presupuesto (`ofertas_comparadas`).
- `es_la_mejor`: `true` si la recomendada es esa (o igual de barata); `false` si no, o si recomienda otras
  fechas u otro destino; `null` si el criterio es `otro` (por ejemplo, un horario) y no se puede comprobar.
- `diferencia_eur`: cuánto más cara es la recomendada que la referencia.

Cada `false` queda además en el log como aviso. En la evaluación, el porcentaje de `es_la_mejor` es una de las métricas.

## Calidad de código (ruff)

`pyproject.toml` (en la raíz) configura **ruff**, que hace dos cosas:

- **Linter** (`ruff check .`): busca errores y malas prácticas sin ejecutar el código (imports sin usar, variables
  no definidas, excepciones mal encadenadas, líneas demasiado largas...). `ruff check . --fix` arregla las que puede.
- **Formateador** (`ruff format .`): deja todo el código con el mismo estilo (sangrías, comillas, saltos de línea).

```powershell
ruff check .
ruff format .
```

Antes de cada commit, los dos deben pasar sin avisos; en el pipeline se ejecutan con `ruff check .` y
`ruff format --check .` para que no entre código que no cumpla.
