# AgenteComparadorDeOfertas – Parte 1: agencias simuladas

3 de noviembre de 2026

## Objetivo y estado

La primera parte del proyecto deja terminadas las tres agencias simuladas (ViajaYa, TravelPlus y MundoTour): tres APIs FastAPI independientes que el agente consultará para comparar ofertas de vuelos de ida y vuelta.

Se empieza por aquí porque el agente depende de ellas para todo, no necesitan Azure (no tienen coste) y se pueden probar en cuanto se terminan.

| Paso | Contenido | Estado |
| --- | --- | --- |
| 1 | Agencias simuladas: `GET /ofertas`, `GET /ofertas/{id}`, `GET /health` | Hecho |
| 2 | Herramientas del agente: `buscar_ofertas` y `detalle_oferta`, normalización a euros | Pendiente |
| 3 | Agente: `POST /chat` con Azure OpenAI y function calling | Pendiente |
| 4 | Evaluación: unas 20 preguntas de prueba, aciertos, tokens y coste | Pendiente |
| 5 | Docker, Container Apps, Terraform y pipeline de Azure DevOps | Pendiente |

## Estructura

El proyecto tiene una carpeta por servicio y la infraestructura aparte; cada API se organiza por capas (routers, schemas, services, repositories).

```
AgenteComparadorDeOfertas/
├── agencias/
│   ├── viajaya/        API de ViajaYa      (hecho)
│   ├── travelplus/     API de TravelPlus   (hecho)
│   └── mundotour/      API de MundoTour    (hecho)
├── agente/
│   ├── app/            core, routers, schemas, services, repositories (vacías)
│   ├── tests/          (vacía)
│   └── evaluacion/     (vacía)
├── infra/              Terraform (vacía)
├── .gitignore
└── README.md
```

Cada agencia tiene la misma estructura interna:

```
app/
├── main.py                          crea la app e incluye los routers
├── core/config.py                   nombre de la agencia, máximo de personas
├── routers/ofertas.py, health.py    endpoints HTTP
├── schemas/oferta.py                modelos Pydantic (formato propio de la agencia)
├── services/oferta_service.py       reglas de negocio y validaciones
└── repositories/oferta_repository.py  datos simulados
tests/test_ofertas.py
requirements.txt
```

![Capas de cada API](img/capas_api.png)

Solo el service decide si una petición es válida; el router traduce su decisión a un código HTTP.

- **Router**: solo HTTP. Recibe los parámetros, llama al servicio y traduce sus errores a 400 o 404.
- **Service**: reglas de negocio (la vuelta no puede ser anterior a la ida, la oferta debe existir). No sabe nada de HTTP: lanza `FechasInvalidasError` y `OfertaNoEncontradaError`.
- **Repository**: el único sitio que toca los datos. Simula la base de datos de la agencia; si fuera una base de datos real, solo cambiaría este archivo.
- **Schemas**: la forma de la respuesta, distinta en cada agencia.

Las carpetas vacías llevan un `.gitkeep` para que Git las guarde. El `.gitignore` excluye `.env`, `.venv/`, las cachés de Python, `.vs/` y el estado de Terraform.

## Endpoints y formatos

Las tres agencias exponen los mismos endpoints, pero cada una responde con un formato distinto, como exige el alcance: así el agente tiene que normalizar los precios a un total en euros antes de comparar.

| Endpoint | Qué hace | Respuestas |
| --- | --- | --- |
| `GET /ofertas?origen&destino&fecha_ida&fecha_vuelta&personas` | Busca vuelos de ida y vuelta; devuelve 10 ofertas | 200; 400 si la vuelta es anterior a la ida; 422 si falta un parámetro o personas no está entre 1 y 9 |
| `GET /ofertas/{id}` | Detalle de una oferta: horarios, equipaje y cancelación | 200; 404 si no existe |
| `GET /health` | Estado del servicio | 200 |

| Agencia | Puerto local | Id de la oferta | Campos | Precio | Fechas |
| --- | --- | --- | --- | --- | --- |
| ViajaYa | 8001 | `id` (VY-…) | En español: `aerolinea`, `ida`, `vuelta`, `escalas` | Total en euros (`precio_total_eur`) | ISO: `2027-03-10T07:10:00` |
| TravelPlus | 8002 | `offer_id` (TP…) | En inglés: `airline`, `outbound`, `inbound`, `stops` | Por persona y en dólares (`price_per_person`) | ISO |
| MundoTour | 8003 | `codigo` (MT-…) | Estructura plana: `ida_fecha`, `ida_hora`, `directo` | Total en céntimos de euro (`importe_centimos`) | `10/03/2027` y la hora aparte |

Ejemplo de una oferta de cada agencia para Madrid–Roma, del 10 al 14 de marzo de 2027, 2 personas (versión de la búsqueda, sin los campos de detalle):

```json
// ViajaYa
{"id": "VY-...", "aerolinea": "Iberia",
 "ida":    {"origen": "Madrid", "destino": "Roma", "salida": "2027-03-10T09:15:00", "llegada": "2027-03-10T11:32:00", "escalas": 0},
 "vuelta": {"origen": "Roma", "destino": "Madrid", "salida": "2027-03-14T18:25:00", "llegada": "2027-03-14T20:41:00", "escalas": 0},
 "pasajeros": 2, "precio_total_eur": 412.0}

// TravelPlus
{"offer_id": "TP...", "airline": "Ryanair",
 "outbound": {"from_city": "Madrid", "to_city": "Roma", "departure": "...", "arrival": "...", "stops": 0},
 "inbound":  {"from_city": "Roma", "to_city": "Madrid", "departure": "...", "arrival": "...", "stops": 1},
 "passengers": 2, "price_per_person": {"amount": 212.99, "currency": "USD"}}

// MundoTour
{"codigo": "MT-...", "compania": "Volotea", "ruta": "Madrid-Roma",
 "ida_fecha": "10/03/2027", "ida_hora": "12:30", "vuelta_fecha": "14/03/2027", "vuelta_hora": "08:00",
 "directo": true, "num_pasajeros": 2, "importe_centimos": 49457}
```

Los valores del ejemplo son ilustrativos; los reales salen de la búsqueda. El detalle (`GET /ofertas/{id}`) añade el equipaje y la política de cancelación, también en el formato de cada agencia.

## Cómo se generan las ofertas

Las ofertas imitan un mercado real: los vuelos de cada ruta y día son los mismos en las tres agencias, y cada agencia los vende con sus propias tarifas, así que lo que más cambia entre ellas es el precio. Todo es determinista: la misma búsqueda devuelve siempre las mismas 10 ofertas.

1. **Vuelos del día (común a las tres agencias).** Para cada ruta y día existen 6 vuelos, con aerolínea, hora, duración y escalas calculados con un hash de la ruta y la fecha (sin la agencia). Uno de cada seis tiene escala.
2. **Precio de referencia de la ruta (común).** Entre 90 y 229 € por persona, ida y vuelta, según la ruta.
3. **Oferta de cada agencia.** Cada agencia combina un vuelo de ida, uno de vuelta (preferiblemente de la misma aerolínea) y una de sus tres tarifas: básica, con maleta de cabina o flexible con maleta facturada.
4. **Precio final** = precio de referencia × factor de la aerolínea (low cost más baratas) × factor de la agencia × variación de ±12 % × factor de la tarifa × personas.
5. **Exactas y alternativas.** De las 10 ofertas, 7 u 8 son exactamente lo buscado y 2 o 3 son alternativas: las mismas fechas con un destino cercano (por ejemplo, Nápoles o Pisa en vez de Roma) o el mismo destino uno o dos días antes o después.

| Agencia | Factor de precio | Tarifas |
| --- | --- | --- |
| ViajaYa | 1,00 (referencia) | básica ×1,00 · cabina ×1,22 · flexible ×1,45 |
| TravelPlus | 0,94 (algo más barata) | básica ×1,00 · cabina ×1,20 · flexible ×1,50 |
| MundoTour | 1,06 (algo más cara) | básica ×1,00 · cabina ×1,18 · flexible ×1,40 |

El agente compara la ruta y las fechas de cada oferta con las pedidas: las exactas son las que filtra por presupuesto y recomienda; las alternativas las pasa aparte y solo las menciona si salen claramente más baratas o si no hay ofertas válidas, diciendo en qué cambian.

Se hizo determinista por dos motivos: los tests necesitan resultados fijos, y en la evaluación del agente la oferta más barata no debe cambiar entre ejecuciones; si no, no se sabría si el agente mejora por un cambio de prompt o por casualidad.

**Ids autocontenidos.** El id es el prefijo de la agencia (`VY-`, `TP-` o `MT-`) seguido de los datos de la búsqueda (origen, destino, fechas, personas y posición de la oferta) codificados en Base64 URL. `GET /ofertas/{id}` decodifica el id y vuelve a generar esa oferta, de modo que:

- El detalle funciona aunque la API se reinicie o haya varias réplicas en Container Apps, y sin haber hecho antes la búsqueda en esa instancia.
- La memoria no crece con cada búsqueda, porque no se guarda nada.
- Un id mal formado o manipulado devuelve 404.

El coste es que los ids son largos (unos 60 caracteres) y dejan ver los datos de la búsqueda, algo aceptable en agencias simuladas.

## Tests y pruebas

Cada agencia tiene 12 tests en `tests/test_ofertas.py`, y los 36 pasan; serán la etapa *Test* del pipeline.

| Test | Qué comprueba |
| --- | --- |
| `test_health` | `/health` responde 200 |
| `test_busqueda_devuelve_diez_ofertas` | una búsqueda devuelve 10 ofertas |
| `test_misma_busqueda_mismo_resultado` | la misma búsqueda da exactamente lo mismo |
| `test_ids_unicos` | no se repite ningún id en una búsqueda |
| `test_detalle_de_una_oferta` | el detalle de una oferta buscada responde 200 |
| `test_detalle_coincide_con_la_busqueda` | el detalle recalculado tiene los mismos datos que la oferta de la búsqueda |
| `test_detalle_tras_reinicio` | el detalle funciona después de recargar el repositorio, como tras un reinicio u otra réplica |
| `test_detalle_inexistente` | un id que no existe da 404 |
| `test_id_manipulado` | un id con el prefijo correcto pero mal formado da 404 |
| `test_fechas_incoherentes` | una vuelta anterior a la ida da 400 |
| `test_siete_u_ocho_exactas_y_el_resto_alternativas` | 7 u 8 ofertas coinciden con lo buscado y el resto cambia de destino o de fechas |
| `test_el_precio_depende_de_las_personas` | con otro número de personas cambian los ids y siguen saliendo 10 ofertas |

**Preparar el entorno** (una vez, en la raíz del proyecto, PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r agencias\viajaya\requirements.txt pytest httpx
```

**Tests automáticos**, dentro de cada agencia:

```powershell
cd agencias\viajaya
pytest -v
```

**Arrancar las APIs**, cada una en su terminal (con el `.venv` activo):

```powershell
cd agencias\viajaya;    uvicorn app.main:app --port 8001 --reload
cd agencias\travelplus; uvicorn app.main:app --port 8002 --reload
cd agencias\mundotour;  uvicorn app.main:app --port 8003 --reload
```

**Probar a mano** en Swagger (`http://localhost:8001/docs`, `8002`, `8003`): `GET /ofertas` con origen Madrid, destino Roma, ida 2027-03-10, vuelta 2027-03-14 y 2 personas; después `GET /ofertas/{id}` con un id de la respuesta. También desde PowerShell:

```powershell
Invoke-RestMethod "http://localhost:8002/ofertas?origen=Madrid&destino=Roma&fecha_ida=2027-03-10&fecha_vuelta=2027-03-14&personas=2" | ConvertTo-Json -Depth 5
```

Para simular que una agencia falla (tolerancia a fallos del MVP), basta con pararla con Ctrl + C mientras se prueba el agente.

## Decisiones y siguiente paso

| Decisión | Motivo |
| --- | --- |
| Tres APIs independientes, una por agencia | El alcance pide tres servicios; cada uno tendrá su imagen Docker y se desplegará y escalará por separado |
| Estructura por capas en cada API | Separa HTTP, reglas de negocio y datos |
| Un formato de respuesta distinto por agencia | El alcance pide formatos distintos, para que el agente tenga que normalizar a euros |
| Solo vuelos, sin hoteles | Hoteles y paquetes están fuera del MVP |
| 10 ofertas por agencia (7 u 8 exactas y 2 o 3 alternativas), deterministas | Suficiente variedad para comparar y filtrar por presupuesto, con tests y evaluación reproducibles |
| Los mismos vuelos en las tres agencias | Como en la realidad, varias agencias venden el mismo vuelo a distinto precio, y así la comparación tiene sentido |
| Ids autocontenidos, sin memoria | El detalle se recalcula desde el id: funciona tras reinicios y con varias réplicas, y la memoria no crece |

**Siguiente paso (paso 2):** las herramientas del agente en `agente/app`. `buscar_ofertas` consultará `GET /ofertas` de las tres agencias en paralelo con httpx y un tiempo máximo de espera, normalizará los tres formatos a una oferta común con el precio total en euros, filtrará por presupuesto mínimo y máximo opcionales y ordenará de más barata a más cara. `detalle_oferta` llamará a `GET /ofertas/{id}` de la agencia que corresponda.

## Actualización (16/11/2026): mercado común

El mercado simulado (vuelos del día, precios base, alternativas e ids autocontenidos) estaba copiado en el
`oferta_repository.py` de cada agencia. Ahora está una sola vez en el paquete `agencias/mercado_comun`; cada
agencia crea su `Mercado` con su nombre, prefijo, factor de precio y tarifas, y mantiene su propio formato de
respuesta, su API y sus tests. Se comprobó que las tres devuelven exactamente los mismos datos que antes.
