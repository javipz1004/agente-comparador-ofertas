# AgenteComparadorDeOfertas – Orquestación entre APIs

16 de noviembre de 2026

## Idea general

El sistema son cuatro APIs FastAPI independientes: tres agencias y el agente. **Las agencias no se conocen entre sí**; el agente es el único orquestador: recibe la petición, decide con el modelo qué hacer, llama a las agencias, junta y compara sus respuestas y contesta.

Las tres agencias comparten el paquete `agencias/mercado_comun` (los vuelos, los precios y los ids del mercado simulado, sin endpoints ni estado), pero cada una sigue siendo una API independiente, con su formato, su puerto y su contenedor.

La orquestación está escrita a mano, **sin framework de agentes** (ni LangChain, ni Semantic Kernel, ni Agent Framework). Con dos herramientas, un bucle propio es más fácil de leer, probar y depurar, y permite controlar cada paso: qué ve el modelo, qué se ejecuta, qué se comprueba y qué se mide.

Reparto de responsabilidades: **el modelo decide y redacta; el código ejecuta y calcula**. El modelo elige la herramienta y sus argumentos; buscar, convertir precios, filtrar, ordenar y comprobar la recomendación lo hace Python.

## Recorrido de una petición

```
POST /chat                                   routers/chat.py
 ├─ comprobar_api_key (X-API-Key)            core/seguridad.py
 └─ agente_service.chat(peticion)            services/agente_service.py
     ├─ _preparar: historial → entrada del modelo (ofertas con referencias cortas) y _Estado
     └─ _ejecutar_bucle (máx. 5 llamadas al modelo)
         ├─ modelo_repository.llamar → Azure OpenAI (Responses API)
         ├─ _contar_uso: tokens y llamadas
         ├─ ¿pide herramientas? → _ejecutar_herramientas: asyncio.gather (en paralelo)
         │   └─ herramientas.ejecutar(nombre, argumentos, refs)
         │       ├─ buscar_ofertas → ofertas_service.buscar_ofertas
         │       │    ├─ validar datos (fechas, personas, presupuesto)
         │       │    ├─ asyncio.gather: _buscar_en_agencia × 3 (en paralelo)
         │       │    │    ├─ agencias_repository.buscar → GET /ofertas
         │       │    │    └─ normalizacion.normalizar → Oferta común
         │       │    └─ ordenar, separar exactas y alternativas, filtrar presupuesto
         │       └─ detalle_oferta → ref → id → agencia por prefijo → GET /ofertas/{id}
         │   └─ el resultado vuelve al modelo como function_call_output
         └─ sin herramientas → respuesta final (Structured Outputs) → sale del bucle
     └─ _componer_respuesta
     ├─ refs → ids reales; se descartan las ofertas inventadas
     ├─ _verificar: ¿es la mejor según el criterio que declara el modelo?
     ├─ métricas (tokens, coste, tiempo) y log
     └─ ChatResponse (respuesta, ofertas, verificación, uso, historial)
```

## Las piezas, capa a capa

### 1. Entrada: router y seguridad

`routers/chat.py` solo traduce HTTP: recibe el `ChatRequest`, llama al servicio y convierte `ModeloNoDisponibleError` en 503. La API key se exige con una dependencia de FastAPI a nivel de router (`dependencies=[Depends(comprobar_api_key)]`), comparada con `secrets.compare_digest`. `/health` queda abierto para que Container Apps pueda comprobar el servicio.

Al arrancar, el `lifespan` de `main.py` lee la configuración con pydantic-settings: si falta una variable obligatoria (endpoint, clave de Azure OpenAI, API key), el agente no arranca y dice cuál falta.

### 2. El bucle del agente

`agente_service.chat` es el orquestador y tiene tres pasos, cada uno en su función: `_preparar` (antes del bucle), `_ejecutar_bucle` y `_componer_respuesta` (después). En cada vuelta del bucle:

1. Llama al modelo con las instrucciones, la conversación, la definición de las herramientas y el esquema de la respuesta final (`RespuestaModelo`).
2. Si el modelo pide herramientas (`function_call`), las ejecuta **todas a la vez** con `asyncio.gather` y añade cada resultado a la conversación (`function_call_output`) con su `call_id`.
3. Si no pide herramientas, la respuesta es la final: sale del bucle.

Como máximo hace 5 llamadas al modelo (`max_iteraciones` en la configuración), para que un modelo que se quede dando vueltas no gaste sin límite. Si se agotan, responde pidiendo que se repita la petición.

Lo que el código sabe en todo momento está en un objeto `_Estado` (una dataclass) que comparten las tres funciones:

| Campo de `_Estado` | Para qué |
| --- | --- |
| `vistas` | Todas las ofertas que el modelo ha podido ver (historial y herramientas), por id. Solo esas se pueden devolver |
| `candidatas` | Todas las ofertas exactas dentro del presupuesto de la última búsqueda (no se envían al modelo). Sirven para verificar la recomendación |
| `entrada` | La conversación que se envía al modelo; crece en cada vuelta |
| `herramientas_usadas`, `sin_respuesta` | Herramientas ejecutadas y agencias que no han respondido |
| `tokens`, `llamadas` | Métricas de la petición |

### 3. Comunicación con el modelo

`modelo_repository.py` es **el único sitio que habla con Azure OpenAI**. Usa el cliente asíncrono `AsyncOpenAI` contra el endpoint `/openai/v1/` con la **Responses API** (`client.responses.parse`):

- `tools`: las dos herramientas en modo estricto, con todos los parámetros obligatorios (los opcionales admiten `null`).
- `parallel_tool_calls=True`: el modelo puede pedir varias herramientas en la misma vuelta.
- `text_format=RespuestaModelo`: **Structured Outputs**; la respuesta final siempre tiene la misma forma (tipo, mensaje, referencias de las ofertas, criterio y motivo).
- Con gpt-5-mini se envía `reasoning: {"effort": "low"}`; con modelos sin razonamiento, `temperature: 0.2`.
- Timeout y 2 reintentos automáticos.

### 4. Herramientas

`herramientas.py` tiene dos partes: la **definición** que ve el modelo (`TOOLS`, JSON Schema) y la **ejecución** (`ejecutar`), que traduce los argumentos y llama al servicio.

- Los errores previsibles (fechas pasadas, oferta inexistente, agencia caída) **no rompen el bucle**: se devuelven al modelo como `{"error": ...}` para que se lo explique al usuario.
- Lo que empieza por `_` (por ejemplo `_candidatas`) se queda en el código y no se envía al modelo.
- Antes de enviarlas al modelo, las ofertas cambian el id largo por una **referencia corta** (`VY-3fa9c1`): el modelo copiaba mal los ids casi idénticos. El código traduce la referencia al id real (`referencias.py`).

### 5. Llamada en paralelo a las agencias

`ofertas_service.buscar_ofertas` es la orquestación con las agencias:

```python
resultados = await asyncio.gather(*(_buscar_en_agencia(a, params) for a in agencias), return_exceptions=True)
```

- Las tres peticiones salen **a la vez**: la búsqueda tarda lo que la agencia más lenta, no la suma de las tres.
- `return_exceptions=True`: si una agencia falla o supera el timeout, su resultado es una excepción en lugar de tirar las demás. Se apunta en `agencias_sin_respuesta` y se sigue con el resto (**tolerancia a fallos**).
- `agencias_repository.buscar` usa `httpx.AsyncClient` con la URL de cada agencia y un **timeout de 5 s** (`TIMEOUT_AGENCIAS_S`). Devuelve la respuesta tal cual: el repositorio solo habla HTTP.
- `normalizacion.normalizar` convierte cada formato a la oferta común: ViajaYa ya viene en euros totales, TravelPlus en dólares por persona y MundoTour en céntimos con fechas dd/mm/aaaa. Son funciones puras, sin red.
- Se marca cada oferta como exacta o alternativa (otras fechas o destino cercano), se ordena por precio y se filtra por presupuesto. Si nada cumple, se proponen las más cercanas.

El **detalle** no necesita preguntar a las tres: el prefijo del id (`VY-`, `TP-`, `MT-`) dice qué agencia lo emitió (`PREFIJOS_ID`), y solo se llama a esa.

### 6. Comprobaciones tras la respuesta del modelo

- Las referencias se traducen a ids y **solo se devuelven ofertas que existen** en `vistas`; las inventadas se descartan y se registran en el log.
- Los precios salen siempre de las agencias, nunca del texto del modelo.
- `_verificar` calcula en Python la mejor oferta según el criterio que declara el modelo (`mas_barata`, `mas_barata_directa`) entre todas las `candidatas`, y devuelve `es_la_mejor` y la diferencia en euros.

### 7. Sin estado en el servidor

Nada de la conversación se guarda en el agente ni en las agencias:

| Qué | Cómo se resuelve sin estado |
| --- | --- |
| Conversación | La respuesta devuelve el `historial`, que el cliente envía en la siguiente petición (se usan los 20 mensajes más recientes) |
| Detalle de una oferta | El id lleva codificada la búsqueda: la agencia recalcula la oferta sin memoria |
| Referencias del modelo | Se calculan con un hash del id: siempre las mismas en cualquier turno |

Así el sistema funciona igual con una o varias réplicas y tras un reinicio, que es lo que pasa en Container Apps al escalar.

### 8. Configuración de las conexiones

Las URLs de las agencias salen de la configuración (`URL_VIAJAYA`, `URL_TRAVELPLUS`, `URL_MUNDOTOUR`), no del código:

| Entorno | URL de ViajaYa |
| --- | --- |
| Local | `http://localhost:8001` |
| Azure Container Apps (previsto) | `http://viajaya` (nombre interno de la app, ingress interno: no accesible desde Internet) |

El mismo código sirve en los dos entornos; solo cambian las variables.

## Gestión de errores

| Situación | Qué pasa |
| --- | --- |
| Una agencia no responde o tarda más del timeout (5 s en local, 15 s en Azure) | Se reintenta una vez (`REINTENTOS_AGENCIAS`; también ante 502, 503 o 504). Si sigue sin responder, se sigue con las demás y se avisa en `agencias_sin_respuesta`; el modelo lo dice en el texto |
| Datos de búsqueda imposibles | La herramienta devuelve `{"error": ...}` y el modelo lo explica |
| El modelo menciona una oferta que no existe | Se descarta y se registra |
| Azure OpenAI falla o no responde | 503 |
| Azure bloquea la petición con su filtro de contenido | Respuesta `fuera_de_ambito`, no 503 |
| El modelo no termina en 5 vueltas | Respuesta pidiendo repetir la petición |
| Falta la API key o es incorrecta | 401 |

## Por qué así se puede probar

Todo lo que habla con el exterior está en `repositories`: `agencias_repository` (HTTP) y `modelo_repository` (Azure OpenAI). En los tests se sustituyen esas dos piezas con `monkeypatch` (respuestas reales de las agencias guardadas en `tests/datos` y un modelo con guion) y todo lo demás se ejecuta de verdad con `TestClient`, sin levantar servidores. La evaluación hace lo contrario: usa el modelo real y las agencias levantadas para medir las decisiones del modelo.
