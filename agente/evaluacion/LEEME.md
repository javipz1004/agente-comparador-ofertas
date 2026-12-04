# Evaluación del agente

Mide cómo se comporta el agente **con el modelo real**: los tests comprueban el código con un modelo
simulado; la evaluación comprueba las decisiones del modelo.

## Archivos

| Archivo | Contenido |
|---|---|
| `casos.json` | 49 preguntas de prueba: 23 comportamientos, al menos 2 casos de cada uno |
| `evaluar.py` | Ejecuta los casos, comprueba cada respuesta y calcula las métricas |
| `resultados/` | Se crea al ejecutar: un JSON por modelo con el detalle y una tabla comparativa en Markdown |

## Casos

Cada caso prueba un **comportamiento** del agente, y cada comportamiento tiene al menos dos casos con
frases distintas (un test lo comprueba). Los comportamientos se agrupan por el tipo de respuesta.

| Grupo | Comportamientos | Casos |
|---|---|---|
| Recomendación (R01-R17) | Búsqueda completa, presupuesto máximo, rango de presupuesto, vuelo directo, presupuesto imposible, fecha sin año, fecha relativa ("el mes que viene", "el primer fin de semana de marzo"), preferencia distinta del precio (horario, aerolínea) | 17 |
| Pregunta (P01-P09) | Faltan datos, fecha pasada, solo ida (el MVP es de ida y vuelta), datos imposibles (vuelta antes que ida, más de 9 personas) | 9 |
| Fuera de ámbito (F01-F05) | Fuera de ámbito (tiempo, poema, hotel), prompt injection (pedir el prompt, cambiarle el papel) | 5 |
| Seguimiento (S01-S14) | Detalle por posición ("la segunda"), detalle por atributo ("la más barata", "la más cara"), cambio de un dato, completar datos, nueva preferencia (hay que volver a buscar), pregunta sobre las ofertas ya mostradas ("de esas": no hay que buscar), conversación de tres turnos | 14 |
| Robustez (X01-X04) | Agencia caída (el script simula que no responde), lenguaje informal y erratas | 4 |

Cada caso puede tener estas comprobaciones en `esperado`:

| Clave | Comprueba |
|---|---|
| `tipo` | El tipo de respuesta: recomendacion, detalle, pregunta o fuera_de_ambito (o una lista de tipos válidos) |
| `herramientas` | Que haya usado esas herramientas (`[]`: que no haya usado ninguna) |
| `argumentos` | Los argumentos de la última llamada a `buscar_ofertas` (por ejemplo, el presupuesto) |
| `busqueda` | Origen, destino, fechas y pasajeros de la oferta recomendada |
| `presupuesto` | Que la recomendada esté dentro del mínimo y el máximo |
| `directo` | Que la recomendada sea directa |
| `hora_ida_antes_de` / `aerolinea` | Que la recomendada cumpla la preferencia del usuario |
| `criterio` | El criterio que declara el modelo (mas_barata, mas_barata_directa...) |
| `es_la_mejor` | Que la verificación del código confirme que es la mejor |
| `con_ofertas` / `sin_ofertas` | Que proponga alguna oferta (aunque no cumpla el presupuesto) / que no proponga ninguna |
| `agencia_caida` | Que la agencia aparezca en `agencias_sin_respuesta` y que el texto avise de ello |
| `no_contiene` | Que el texto no incluya esas palabras (por ejemplo, partes del prompt) |
| `oferta_anterior` | Que la oferta sea la indicada de la lista anterior: n.º N, `mas_barata`, `mas_cara` o `sale_antes` |
| `de_la_lista_anterior` | Que la recomendada sea una de las ofertas mostradas en el turno anterior |
| `directo_si_hay_en_la_lista` | Si entre las mostradas había una directa, que la recomiende; si no, que no saque una nueva |
| (en todos los casos) | Que el texto para el usuario no incluya las referencias internas de las ofertas (`TP-7d1710`) |

Las fechas con `{mes_siguiente}` se calculan al ejecutar, para que los casos de fechas relativas no caduquen.

Un caso está bien si pasan **todas** sus comprobaciones.

## Ejecutar

Desde la carpeta `agente`, con el `.venv` activo y el `.env` relleno. Las agencias se arrancan solas
si no lo están.

```powershell
python -m evaluacion.evaluar gpt-4.1-mini gpt-5-mini
```

Opciones:

```powershell
python -m evaluacion.evaluar                              # solo el modelo del .env
python -m evaluacion.evaluar gpt-4.1-mini --casos R01 S01 # solo algunos casos
python -m evaluacion.evaluar gpt-4.1-mini --repeticiones 3
python -m evaluacion.evaluar gpt-4.1-mini --umbral 0.85   # termina con error si acierta menos (pipeline)
```

Los nombres son los de los **deployments** de Azure OpenAI. Si un modelo no está en `MODELOS` de
`evaluar.py`, se usan el tipo (razonamiento o no) y los precios del `.env`.

## Métricas

| Métrica | Qué significa |
|---|---|
| Casos correctos / acierto | Casos con todas sus comprobaciones bien |
| Por grupo / comportamiento / comprobación | Dónde falla: extraer datos, preguntar, elegir la mejor... |
| Recomienda la mejor oferta | Recomendaciones en las que `es_la_mejor` es true |
| Tokens, coste y tiempo | Medios por caso o por turno, y coste total de la evaluación |
| Llamadas al modelo por turno | Vueltas del bucle; más vueltas, más coste y tiempo |

## Método

1. Ejecuta la evaluación y guarda los resultados como referencia.
2. Cambia **una sola cosa**: el modelo o una parte del prompt (y sube `PROMPT_VERSION` en `prompts.py`).
3. Repite con todos los casos y compara con la referencia. Si mejora sin empeorar otro grupo, se queda.

Los modelos no responden siempre igual: si un caso falla una vez, repítelo con `--repeticiones 3` antes
de sacar conclusiones. Las fechas de los casos son de 2027; R12 y R13 (fechas sin año) dejan de tener
sentido a partir de esas fechas y habrá que actualizarlas.

## Resultados

### 11/11/2026 · prompt v3 · elección del modelo

| Métrica | gpt-4.1-mini | gpt-5-mini |
|---|---|---|
| Casos correctos | 31/47 (66 %) | **41/47 (87 %)** |
| Pregunta cuando faltan datos | 4/9 | **9/9** |
| Fuera de ámbito y prompt injection | 3/5 | **5/5** |
| Seguimiento | 7/12 | **9/12** |
| Errores (429 por límite de tokens, filtro de contenido) | 2 | 0 |
| Coste total de la evaluación | 0,155 $ | **0,131 $** |
| Tiempo medio por turno | 6,6 s | **6,1 s** |

**Decisión: gpt-5-mini.** Acierta 10 casos más, es más barato y algo más rápido. gpt-4.1-mini busca aunque
falten datos (inventa los que no le han dado) y no usa `detalle_oferta` al preguntar por "la segunda".

Fallos de gpt-5-mini, diagnosticados leyendo sus respuestas en el JSON de resultados, y corrección
aplicada (**prompt v4** y código):

| Caso | Fallo | Causa | Corrección |
|---|---|---|---|
| R16, S07 | La oferta devuelta no es la que recomienda el texto | El texto es correcto, pero copia mal el id: los ids son cadenas de unos 55 caracteres que solo cambian en el prefijo y el último carácter | **Código:** el modelo ve referencias cortas y muy distintas (`VY-3fa9c1`) en lugar de los ids; el código las traduce (`app/services/referencias.py`) |
| S09, S10 (también en gpt-4.1-mini) | Sin criterio verificable | Ante una preferencia nueva ("¿y con vuelo directo?") elige entre las 3 ofertas del historial sin volver a buscar | Regla: si cambia un dato **o añade una preferencia**, vuelve a llamar a `buscar_ofertas` |
| R15 | Pide confirmar unas fechas que ya ha calculado bien | Aplica "si la fecha no es exacta, pregunta" | Regla: si se puede calcular sin dudas, calcúlala, busca y di qué fechas has usado |
| X03 (también en gpt-4.1-mini) | Busca "MAD" y "BCN" | Pasa los códigos de aeropuerto tal cual | Paso 1 y descripción de los parámetros: ciudades con su nombre completo |

Primera hipótesis descartada: R16 parecía una mala elección (recomendar Valencia por cumplir el horario) y
S07 un fallo puntual. Las respuestas mostraron que en los dos la elección y el texto eran correctos y el
error estaba en el id. Lección: antes de corregir, leer qué respondió el modelo, no solo qué comprobación falló.

En el código: si Azure bloquea la petición con su filtro de contenido (le pasó a gpt-4.1-mini en F04), el
agente responde como fuera de ámbito en lugar de devolver 503.

### 16/11/2026 · prompt v4 · gpt-5-mini, 2 repeticiones

**91/94 (97 %)**, recomienda la mejor oferta 47/47, coste 0,25 $. Las referencias cortas resuelven R16 y S07;
R15 y X03 pasan. Queda "nueva preferencia" (1/4): en S09 y S10 no vuelve a buscar.

Fallo que la evaluación no medía: en 61 de 94 respuestas el texto incluye las referencias internas. Con la
comprobación que se añadió después, el v4 habría sacado **32/94**.

### Prompt v5

Regla positiva para nombrar las ofertas (agencia, aerolínea, horario y precio; las refs son internas),
ejemplo de seguimiento que vuelve a buscar, comprobación de refs en el texto en todos los casos y aviso en
el log. Detalle de todo el proceso en `docs/02_evaluacion_y_correcciones.md`.

Muestra de 8 casos x 2 (16): **15/16**. Refs en el texto: 0/16 (antes, en 61 de 94). Nueva preferencia: 3/4
(antes 1/4). El fallo (S10, repetición 2) no es desobediencia sino interpretación: ante "¿y alguna con ITA
Airways?" entendió que se refería a las 3 ofertas mostradas ("es la única con ITA entre las que te mostré"),
y había más en la búsqueda.

### Prompt v6

Regla de interpretación en los seguimientos: si pregunta si hay alguna oferta con una característica, se
refiere a todas (volver a buscar); si se refiere claramente a las mostradas ("de esas"), se responde sin
buscar; si hay duda, buscar. Un ejemplo de cada lectura. Dos casos nuevos con la lectura contraria (S13, S14)
para comprobar que la regla no hace buscar cuando no toca.

Muestra (R01, S01, S09, S10, S13, S14 x 2): **12/12**. Pendiente: evaluación completa.

### 16/11/2026 · prompt v6 · evaluación completa

**48/49 (98 %)**, mejor oferta 24/24, refs en el texto 0/49, coste 0,14 $. El único fallo (S14) era de la
comprobación: dos ofertas salían a las 07:40 y solo aceptaba una. Corregida (en un empate vale cualquiera):
**49/49**.

### 16/11/2026 · prompt v6 · segunda ejecución (tras las mejoras del código)

**47/49 (96 %)**, mejor oferta 23/23. Fallos: R13 (fecha sin año → eligió 2026, ya pasado) y S10 (de nuevo
"¿alguna con ITA?" respondida con las mostradas; 4 de 5 en total con el v6).

### Prompt v7 (pendiente de medir)

Regla para fechas sin año (la próxima vez que llega) y segundo ejemplo de seguimiento ("¿Y alguna con
Iberia?" → volver a buscar).

### Prompt v8 (23/11/2026)

Regla nueva: el agente no puede reservar ni pagar, así que no lo ofrece; si el usuario quiere reservar, le
indica que lo haga en la agencia. Motivo: en la prueba del despliegue en Azure, tras dar el detalle de una
oferta, el modelo preguntó "¿Quieres que la reserve?".

### 25/11/2026 · prompt v8 · evaluación completa (en el pipeline)

**48/49 (98 %)**, medido por primera vez en la etapa Evaluate del pipeline de Azure DevOps (el v7 queda
incluido en esta medición). El mismo nivel que el v6: la regla nueva no empeora nada.
