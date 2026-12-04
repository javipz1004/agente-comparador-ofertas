# AgenteComparadorDeOfertas – Guía de lo realizado

25 de noviembre de 2026

## Estado

Los cinco pasos del plan están hechos: agencias, herramientas y agente probados con tests (12 por agencia, 4 del mercado común y 67 del agente), evaluados con el modelo real (49 casos; prompt v8: 48/49) y desplegados en Azure Container Apps con Terraform, monitorización en Application Insights y un pipeline de Azure DevOps que prueba, construye, evalúa y despliega en cada cambio.

AgenteComparadorDeOfertas es un agente de IA que recibe una petición en lenguaje natural, consulta tres agencias de viaje simuladas, compara sus ofertas de vuelos y recomienda la mejor explicando por qué.

| Paso | Contenido | Estado |
| --- | --- | --- |
| 1 | Agencias simuladas: ViajaYa, TravelPlus y MundoTour | Hecho |
| 2 | Herramientas del agente: búsqueda, normalización a euros, filtro de presupuesto | Hecho |
| 3 | Agente: `POST /chat` con Azure OpenAI y function calling | Hecho |
| 4 | Evaluación: 49 casos, elección del modelo (gpt-5-mini) y correcciones (ver `02_evaluacion_y_correcciones.md`) | Hecho (v6: 48/49 y 49/49 con la comprobación corregida; v8: 48/49) |
| 5 | Contenedores, Terraform, Container Apps, Application Insights (panel y alertas), interfaz de chat y pipeline de Azure DevOps (ver `04_despliegue_en_azure.md`) | Hecho |

La memoria detallada de las agencias está en `docs/01_agencias_simuladas.md`; cómo instalar y ejecutar, en el `README.md`.

## Funcionalidades implementadas

Las doce funcionalidades del MVP están implementadas.

| Funcionalidad del MVP | Estado | Dónde está |
| --- | --- | --- |
| Búsqueda de vuelos de ida y vuelta a partir de lenguaje natural | Hecho | `POST /chat`, herramienta `buscar_ofertas` |
| Consulta a las tres agencias en paralelo, con formatos distintos | Hecho | `agencias/`, `ofertas_service.py` |
| Precios a un total en euros y ordenados de más barata a más cara | Hecho | `normalizacion.py` |
| Filtro por presupuesto (rango o máximo) y, si no hay nada, las más cercanas | Hecho | `ofertas_service.py` |
| Recomendación explicada de la mejor oferta | Hecho | `prompts.py`, Structured Outputs |
| Detalle de una oferta (horarios, equipaje, cancelación) | Hecho | `GET /ofertas/{id}`, herramienta `detalle_oferta` |
| Memoria dentro de la conversación | Hecho | Campo `historial` de la respuesta |
| Pedir los datos que faltan | Hecho | Reglas del prompt |
| Tolerancia a fallos de las agencias | Hecho | Campo `agencias_sin_respuesta` |
| Métricas de tokens, coste y tiempo, registradas | Hecho | Campo `uso` y log por petición |
| Evaluación del agente | Hecho | `agente/evaluacion/`, etapa Evaluate del pipeline |
| Despliegue automatizado en Azure | Hecho | `infra/`, `azure-pipelines.yml`, `docs/04_despliegue_en_azure.md` |

Añadidas durante el desarrollo, fuera del alcance inicial:

| Funcionalidad | Para qué sirve |
| --- | --- |
| Verificación de la mejor oferta (`verificacion.es_la_mejor`) | El código comprueba si la recomendada es la mejor según el criterio que declara el modelo |
| Alternativas con otras fechas o destinos cercanos | Ofrecer opciones parecidas sin mezclarlas con lo pedido |
| Mercado común: los mismos vuelos en las tres agencias | Que la comparación tenga sentido: lo que cambia es sobre todo el precio |
| Ids autocontenidos | El detalle funciona tras un reinicio o con varias réplicas |
| API key en `POST /chat` | Que nadie sin clave use el agente y gaste tokens |
| Rechazo de fechas pasadas | Evitar búsquedas imposibles |
| Historial recortado a los 20 mensajes más recientes | Limitar tokens y coste en conversaciones largas |
| Configuración validada al arrancar (pydantic-settings) | Si falta una variable obligatoria, el agente no arranca y dice cuál |
| Referencias cortas de las ofertas (`VY-3fa9c1`) | El modelo copiaba mal los ids largos y casi idénticos |
| Reintento ante agencias que no responden | Tolerar el arranque en frío de las agencias en Azure (escalan a cero) |
| Telemetría en Application Insights, panel y alertas | Ver peticiones, tiempos, coste, tokens y fallos; avisar por correo |
| Interfaz de chat (Streamlit, en local) | Probar y enseñar el agente sin Swagger |

"Hecho" significa implementado, probado con tests (modelo simulado) y medido con la evaluación (modelo real).

## Paso a paso

El proyecto se construyó de dentro hacia fuera: primero las agencias, de las que depende todo, luego las herramientas y por último el agente, mejorando cada pieza tras revisarla.

### 1. Estructura del proyecto

Una carpeta por servicio, con sus dependencias y sus tests, y la infraestructura y la documentación aparte. Cada API se organiza por capas: `routers` (solo HTTP), `services` (reglas de negocio), `repositories` (acceso a datos y a otras APIs), `schemas` (modelos Pydantic) y `core` (configuración y seguridad). Cada función y clase lleva un comentario con su idea.

```
AgenteComparadorDeOfertas/
├── agencias/viajaya, travelplus, mundotour/   app/ (capas), tests/, requirements.txt
├── agencias/mercado_comun/                     paquete compartido: vuelos, precios e ids del mercado simulado
├── agente/                                     app/ (capas), tests/ (+ datos/), evaluacion/, .env.example
├── infra/                                      Terraform (infra/terraform) y script de imágenes (infra/scripts)
├── interfaz/                                   interfaz de chat en Streamlit
├── azure-pipelines.yml                         pipeline: Cambios → Test → Build → Evaluate → Deploy
├── docker-compose.yml                          los 4 servicios en local (Rancher Desktop)
├── docs/                                       memoria y guías
├── .gitignore
└── README.md
```

### 2. Agencias simuladas

1. Tres APIs FastAPI independientes con `GET /ofertas`, `GET /ofertas/{id}` y `GET /health`, cada una con su formato: ViajaYa en español y euros totales, TravelPlus en inglés y dólares por persona, MundoTour plano, con fechas dd/mm/aaaa y precio en céntimos.
2. Datos deterministas: la misma búsqueda da siempre las mismas ofertas, para que los tests y la evaluación sean reproducibles.
3. Ids autocontenidos: el id lleva codificados los datos de la búsqueda, así el detalle se recalcula sin memoria y funciona tras reinicios o con varias réplicas.
4. Mercado común: los mismos vuelos en las tres agencias; cambian sobre todo el precio (factor de agencia, tarifa y ±12 %).
5. 10 ofertas por agencia: 7 u 8 exactas y 2 o 3 alternativas con otras fechas o un destino cercano.

### 3. Herramientas del agente

1. `agencias_repository.py` llama a las tres agencias con httpx y un tiempo máximo de espera.
2. `normalizacion.py` convierte los tres formatos a una oferta común con el precio total en euros (funciones puras, sin red).
3. `ofertas_service.py` consulta las agencias en paralelo, sigue si alguna falla, separa exactas y alternativas, filtra por presupuesto, ordena y propone las más cercanas si nada cumple.
4. `herramientas.py` define para el modelo `buscar_ofertas` (con presupuesto mínimo y máximo opcionales) y `detalle_oferta`, en modo estricto, y las ejecuta.

### 4. Agente

1. `POST /chat` y `GET /health`, con el bucle propio en `agente_service.py`: el modelo decide qué herramienta usar, el código la ejecuta y le devuelve el resultado, hasta la respuesta final (máximo 5 llamadas).
2. Prompt por partes en `prompts.py` (rol, contexto, pasos, reglas, ejemplos y formato), con número de versión; Responses API y Structured Outputs para que la respuesta final tenga siempre la misma forma.
3. Comprobación del contenido: se descartan los ids que el modelo invente y los precios salen siempre de las agencias.
4. Historial en la respuesta, listo para copiarlo en la siguiente petición; se envían al modelo los 20 mensajes más recientes.
5. Verificación de la mejor oferta: el modelo declara su criterio y el código calcula la referencia y devuelve `es_la_mejor`.
6. API key en la cabecera `X-API-Key` para `POST /chat`.
7. Configuración con pydantic-settings (`Settings` y `get_settings` con `lru_cache`), validada al arrancar.

| Decisión | Motivo |
| --- | --- |
| Lo determinista en Python y no en el modelo | Precios, filtros y orden exactos y comprobables; el modelo solo decide y redacta |
| Sin estado en el servidor (historial e ids autocontenidos) | Funciona igual con una o varias réplicas y tras reinicios |
| Tests con el modelo simulado y respuestas reales capturadas | Comprueban el código sin red ni coste; el modelo real se mide en la evaluación |
| Agencias con ingress interno y agente con externo (en Azure) | Exponer a Internet solo lo necesario |

## Cómo funciona una petición a /chat

El modelo solo decide qué hacer y redacta; buscar, convertir precios, filtrar y comprobar lo hace el código.

![Flujo de POST /chat](img/flujo_chat.png)

1. El usuario envía el mensaje y el historial con su API key; el router valida ambos.
2. El bucle llama al modelo. Si pide `buscar_ofertas` o `detalle_oferta`, el código la ejecuta y le devuelve el resultado; se repite hasta la respuesta final.
3. La búsqueda consulta las tres agencias a la vez, convierte los precios a euros totales, filtra por presupuesto, ordena y separa las alternativas.
4. Con la respuesta final del modelo, el código descarta ids inventados, calcula la verificación de la mejor oferta y devuelve ofertas, métricas e historial.

## Cómo comprobarlo

Hay tres niveles de comprobación: los tests (el código), la prueba manual en Swagger (el sistema completo) y la verificación de cada recomendación (la decisión del modelo).

**1. Tests** (con el `.venv` activo, desde la raíz del proyecto). Deben salir 12, 12, 12 y 67 *passed* (y 4 del mercado común en `agencias\mercado_comun`):

```powershell
cd agencias\viajaya;  pytest
cd ..\travelplus;     pytest
cd ..\mundotour;      pytest
cd ..\..\agente;      pytest
```

**2. Prueba manual del sistema completo.** Requiere el `agente\.env` con `OPENAI_ENDPOINT`, `OPENAI_API_KEY` y `API_KEY_AGENTE`, y cuatro terminales:

```powershell
cd agencias\viajaya;    uvicorn app.main:app --port 8001
cd agencias\travelplus; uvicorn app.main:app --port 8002
cd agencias\mundotour;  uvicorn app.main:app --port 8003
cd agente;              uvicorn app.main:app --port 8000 --reload
```

En `http://localhost:8000/docs`: pulsar **Authorize**, pegar la API key y probar `POST /chat` con `{"mensaje": "Quiero ir de Madrid a Roma del 10 al 14 de marzo de 2027, somos 2, máximo 500 euros"}`. Para seguir la conversación, copiar el campo `historial` de la respuesta en la siguiente petición.

**3. Verificación de la recomendación.** Cada recomendación trae el campo `verificacion`, calculado por el código:

| Campo | Significado |
| --- | --- |
| `criterio` | Cómo dice el modelo que ha elegido: `mas_barata`, `mas_barata_directa` u `otro` |
| `oferta_referencia_id` | La mejor según ese criterio, calculada en Python entre todas las ofertas válidas |
| `es_la_mejor` | `true` si acertó; `false` si había una mejor o recomendó otras fechas o destino; `null` si no se puede comprobar |
| `diferencia_eur` | Cuánto más cara es la recomendada que la referencia |
| `ofertas_comparadas` | Cuántas ofertas válidas había |

Los códigos de error de `POST /chat`: 401 sin API key o con una incorrecta, 422 si el cuerpo no tiene el formato esperado y 503 si Azure OpenAI no responde.

## Pendiente y siguientes pasos

El MVP está terminado y desplegado. Posibles mejoras:

- Rellenar `agencias_sin_respuesta` también cuando falla el detalle de una oferta.
- Traducir en la normalización los textos de TravelPlus que llegan en inglés ("Personal item only", "Non-refundable").
- Claves distintas para local y Azure.
- Fuera del MVP: herramientas `info_destino` y `reservar` (con aprobación del usuario), memoria entre conversaciones, red privada y Key Vault, publicar la interfaz con Entra ID, y valorar un framework de agentes (Microsoft Agent Framework o LangGraph) si el agente crece en herramientas, memoria o número de agentes.

## Pregunta abierta

**¿Hay que proteger la integridad del historial?** El agente no guarda la conversación: el cliente envía el
`historial` en cada petición, y las ofertas que trae se aceptan como "vistas" y se pueden devolver. Un cliente
malintencionado podría enviar un historial con una oferta inventada (por ejemplo, Madrid-Roma a 1 €) y el
agente la daría por buena.

- **Solución propuesta:** que el agente firme el historial con HMAC y una clave secreta al devolverlo, y
  compruebe la firma al recibirlo; si alguien lo modifica, se rechaza (401/422).
- **Alternativa:** volver a pedir a la agencia cada oferta del historial antes de usarla (gracias a los ids
  autocontenidos se puede, pero cuesta una llamada por oferta).
- **Por qué no está hecho:** en el MVP solo hay un cliente de confianza (Swagger, con API key) y no hay
  reservas ni pagos; el riesgo es bajo. Pendiente de decidir.
