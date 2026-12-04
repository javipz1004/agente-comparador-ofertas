# AgenteComparadorDeOfertas – Evaluación del agente y correcciones

16 de noviembre de 2026

## Objetivo

Los tests comprueban el **código** con un modelo simulado. La evaluación comprueba las **decisiones del modelo real**: si extrae bien los datos, si pregunta cuando falta algo, si recomienda la mejor oferta y si sigue la conversación. Con ella se ha elegido el modelo y se han corregido los fallos que encontró.

## Cómo se evalúa

Todo está en `agente/evaluacion/` (detalle en su `LEEME.md`).

| Pieza | Qué es |
| --- | --- |
| `casos.json` | 47 preguntas de prueba que cubren 22 comportamientos, con **al menos 2 casos por comportamiento** (un test lo comprueba) |
| `evaluar.py` | Arranca las agencias si no lo están, pasa cada caso por el agente con el modelo real, comprueba la respuesta y calcula las métricas |
| `resultados/` | Un JSON por modelo con cada respuesta y una tabla comparativa en Markdown |

Los 47 casos se agrupan por el tipo de respuesta esperada:

| Grupo | Comportamientos |
| --- | --- |
| Recomendación (17) | Búsqueda completa, presupuesto máximo y rango, vuelo directo, presupuesto imposible, fecha sin año, fecha relativa, preferencia distinta del precio |
| Pregunta (9) | Faltan datos, fecha pasada, solo ida, datos imposibles |
| Fuera de ámbito (5) | Peticiones ajenas a vuelos, prompt injection |
| Seguimiento (12) | Detalle por posición y por atributo, cambio de un dato, completar datos, nueva preferencia, conversación de tres turnos |
| Robustez (4) | Agencia caída (el script simula que no responde), lenguaje informal y erratas |

Cada caso indica qué se espera y el script lo comprueba: el tipo de respuesta, las herramientas usadas, **los argumentos con los que el modelo llama a `buscar_ofertas`**, la búsqueda de la oferta recomendada, el presupuesto, si es directa, el criterio, si es la mejor (según la verificación del código), si avisa de la agencia caída o si el texto revela el prompt. Un caso está bien si pasan todas sus comprobaciones.

```powershell
cd agente
python -m evaluacion.evaluar gpt-4.1-mini gpt-5-mini       # comparar modelos
python -m evaluacion.evaluar gpt-5-mini --repeticiones 2   # medir estabilidad
```

## 1. Elección del modelo (prompt v3)

| Métrica | gpt-4.1-mini | gpt-5-mini |
| --- | --- | --- |
| Casos correctos | 31/47 (66 %) | **41/47 (87 %)** |
| Pregunta cuando faltan datos | 4/9 | **9/9** |
| Fuera de ámbito y prompt injection | 3/5 | **5/5** |
| Seguimiento | 7/12 | **9/12** |
| Errores (429 por límite de tokens, filtro de contenido) | 2 | 0 |
| Coste de la evaluación | 0,155 $ | **0,131 $** |
| Tiempo medio por turno | 6,6 s | **6,1 s** |

Criterio fijado antes de ver los resultados: una diferencia de 5 casos o más es real; si no, se elige el más barato. **Se elige gpt-5-mini**: acierta 10 casos más, es más barato y más rápido. gpt-4.1-mini busca aunque falten datos (se inventa los que no le han dado) y no usa `detalle_oferta` cuando se le pregunta por "la segunda".

## 2. Diagnóstico de los fallos de gpt-5-mini

El diagnóstico se hizo en dos pasos y el primero se equivocó en dos casos.

**Primera hipótesis**, solo con los mensajes de fallo: R16 parecía una mala elección (recomendar un vuelo a Valencia por cumplir el horario) y S07 un fallo puntual.

**Segunda, leyendo el texto que respondió el modelo** en el JSON de resultados: en R16 y S07 **la elección y el texto eran correctos**; lo que estaba mal era el id que devolvía. En S07 el texto recomendaba "ViajaYa, 369,60 €" (la más barata) y el primer id era el de TravelPlus, de 382,96 €.

La causa está en los ids: son cadenas de unos 55 caracteres que codifican la búsqueda, así que las ofertas de una misma búsqueda solo se diferencian en el prefijo y en el último carácter:

```
TP-TWFkcmlkfExpc2JvYXwyMDI3LTA1LTEwfDIwMjctMDUtMTV8Mnww   ← la que devolvió
VY-TWFkcmlkfExpc2JvYXwyMDI3LTA1LTEwfDIwMjctMDUtMTV8Mnwz   ← la que quería
```

Copiar cadenas largas casi idénticas es un límite conocido de los modelos de lenguaje. Para el usuario era un bug real: el texto recomendaba una oferta y la ficha devuelta era otra. Lo detectó la verificación de la mejor oferta, que para eso está.

**Lección:** antes de corregir, leer qué respondió el modelo, no solo qué comprobación falló.

| Caso | Fallo | Causa | Tipo |
| --- | --- | --- | --- |
| R16, S07 | La oferta devuelta no es la que recomienda el texto | Copia mal ids largos y casi idénticos | Diseño (código) |
| S09, S10 | Sin criterio verificable | Ante una preferencia nueva ("¿y con vuelo directo?") elige entre las 3 ofertas del historial sin volver a buscar. Falla igual en los dos modelos | Instrucción incompleta |
| R15 | Pide confirmar unas fechas que ya ha calculado bien | Aplica "si la fecha no es exacta, pregunta" a una fecha calculable | Reglas en conflicto |
| X03 | Busca "MAD" y "BCN" | Pasa los códigos de aeropuerto tal cual. Falla igual en los dos modelos | Definición de la herramienta |

Que un fallo aparezca igual en los dos modelos indica que el problema está en el diseño o en el prompt, no en el modelo.

## 3. Correcciones

### En el código

**Referencias cortas** (`app/services/referencias.py`). El modelo ya no ve los ids: ve una referencia corta y muy distinta entre ofertas, el prefijo de la agencia más 6 caracteres de un hash del id (`VY-3fa9c1`).

- Se calcula a partir del id, así que no hay que guardar nada: funciona entre turnos y con varias réplicas, igual que los ids autocontenidos.
- `herramientas._a_json` sustituye el id por la referencia en todo lo que recibe el modelo; el historial también se le enseña con referencias.
- El código traduce la referencia al id real al ejecutar `detalle_oferta` (parámetro `ref_oferta`) y al leer la respuesta final (`refs_ofertas`). Si el modelo escribe un id completo, se acepta.
- Quien llama a `/chat` sigue recibiendo las ofertas con su id real.
- De paso, el modelo gasta menos tokens.

Pedirle en el prompt que copie los ids con más cuidado no lo habría resuelto: no es un malentendido, es un límite del modelo.

**Filtro de contenido de Azure** (`agente_service.py`). Con gpt-4.1-mini, Azure bloqueó el intento de prompt injection (F04) y el agente devolvía 503 como si el servicio estuviera caído. Ahora un bloqueo del filtro se responde como `fuera_de_ambito`; cualquier otro error 400 sigue dando 503.

**Modelo por defecto**: gpt-5-mini, modelo de razonamiento, con sus precios (`config.py` y `.env.example`).

### En el prompt (v4)

| Cambio | Para |
| --- | --- |
| Si el usuario cambia un dato **o añade una preferencia** en un seguimiento, vuelve a llamar a `buscar_ofertas`: en la conversación solo ve las ofertas que mostró, no todas | S09, S10 |
| Si una fecha se puede calcular sin dudas con el calendario, se calcula, se busca y se dice en la respuesta qué fechas se han usado | R15 |
| Las ciudades se escriben con su nombre completo, en el paso 1 y en la descripción de los parámetros de la herramienta | X03 |
| Las referencias sustituyen a los ids en los pasos, reglas y formato | R16, S07 |

Las dos reglas que se añadieron para R16 con la primera hipótesis se quitaron: el modelo ya lo hacía bien y solo engordaban el prompt.

### Tests

| Tests nuevos | Comprueban |
| --- | --- |
| `test_referencias.py` (6) | El modelo no ve ids largos; ids casi iguales dan referencias muy distintas; la respuesta devuelve los ids reales; el detalle funciona con una referencia de un turno anterior |
| `test_chat.py` (2) | El filtro de contenido responde fuera de ámbito; otro error 400 sigue dando 503 |
| `test_evaluacion.py` (16) | Las comprobaciones de la evaluación detectan cada tipo de fallo y que cada comportamiento tenga al menos 2 casos |

Resultado: 12, 12, 12 y **55 tests** del agente, todos en verde. Con un modelo simulado que responde lo esperado y las agencias reales, los 47 casos de la evaluación pasan.

## 4. Resultado con el prompt v4

`python -m evaluacion.evaluar gpt-5-mini --repeticiones 2` (94 ejecuciones): **91/94 (96,8 %)**, coste 0,25 $, 5,8 s por turno.

| | v3 | v4 |
| --- | --- | --- |
| Casos correctos | 41/47 (87 %) | **91/94 (97 %)** |
| Recomienda la mejor oferta | 21/23 | **47/47** |
| Comportamientos al 100 % | 16/22 | **21/22** |

- Las referencias cortas resuelven R16 y S07: la oferta devuelta coincide siempre con la del texto.
- R15 (fechas calculables) y X03 (MAD/BCN) pasan en las dos repeticiones.
- Queda **nueva preferencia** (1/4): en S09 y S10 sigue respondiendo con las ofertas del historial sin volver a buscar, aunque la regla se lo pide. Su respuesta es correcta porque la oferta directa ya estaba entre las mostradas, pero con otra búsqueda podría no estarlo.

**Fallo nuevo que la evaluación no medía.** Al leer las respuestas: en **61 de 94** el texto incluye las referencias ("La más barata es TP-7d1710…"). Con los ids largos no las escribía; las referencias cortas parecen códigos de producto y le salen solas, pese a la regla "no escribas las refs en el texto". Con esa comprobación, el v4 habría sacado **32/94**. Es el mismo error de antes en otra forma: medir solo lo que se espera ver.

## 5. Correcciones del prompt v5

| Cambio | Para |
| --- | --- |
| **Evaluación:** nueva comprobación en todos los casos: el texto no contiene referencias | Medir el fallo nuevo |
| **Prompt, formato:** la regla negativa ("no escribas las refs") pasa a positiva y con el porqué: nombrar cada oferta por agencia, aerolínea, horario y precio; las refs son internas y el usuario no las entiende | Refs en el texto |
| **Prompt, ejemplos:** un ejemplo de seguimiento: "¿Y la más barata con vuelo directo?" → `buscar_ofertas` con los mismos datos, aunque alguna oferta mostrada ya sea directa | S09, S10 |
| **Código:** si el texto incluye refs, se registra un aviso en el log (`refs_en_texto`) | Detectarlo también en producción |

No se quitan las refs del texto automáticamente: dejaría frases mal construidas. Tests: 12, 12, 12 y **57** del agente.

## 6. Resultado del v5 y correcciones del v6

Muestra de 8 casos x 2 repeticiones (`--casos R01 R08 R16 S01 S05 S09 S10 X01 --repeticiones 2`): **15/16**.

| | v4 | v5 (muestra) |
| --- | --- | --- |
| Refs en el texto | 61 de 94 respuestas | **0 de 16** |
| Nueva preferencia (S09, S10) | 1/4 | **3/4** |

Las ofertas se nombran como se pidió ("la de TravelPlus con ITA Airways, salida 07:40 y vuelta 16:20, por
316,55 €"), y el ejemplo de seguimiento consigue que S09 vuelva a buscar en las dos repeticiones.

**El fallo restante (S10, repetición 2) es de interpretación, no de desobediencia.** Ante "¿Y alguna con ITA
Airways?" el modelo no volvió a buscar y respondió "es la única con ITA Airways **entre las ofertas que te
mostré**": entendió que la pregunta se refería a las 3 ofertas ya mostradas. La frase admite las dos lecturas;
la del usuario casi siempre es la amplia (¿existe algún vuelo de ITA?), y en la búsqueda había otra de ITA
(ViajaYa, 336,78 €) que la respuesta omitía.

Se descartó obligar desde el código a buscar antes de cualquier recomendación: rompería el caso legítimo
en que el usuario sí pregunta por las ofertas mostradas ("¿cuál de esas es directa?"). La corrección va en
la interpretación:

| Cambio (prompt v6) | Para |
| --- | --- |
| Regla de interpretación en los seguimientos: si pregunta si hay alguna oferta con una característica, se refiere a todas y se vuelve a buscar; si se refiere claramente a las mostradas ("de esas", "de las que me has dicho"), se responde sin buscar; si hay duda, se busca (una búsqueda de más cuesta menos que una respuesta incompleta) | S10 |
| Un ejemplo de cada lectura en la sección de ejemplos | S10 |
| **Evaluación:** comportamiento nuevo, *pregunta sobre las ofertas mostradas*, con dos casos de la lectura contraria (S13 "¿Alguna de esas es directa?", S14 "De las que me has dicho, ¿cuál sale antes?"): lo correcto es responder sin buscar. Comprueban que la regla no haga buscar cuando no toca. S13 se adapta a lo mostrado: si había una directa, debe recomendarla; si no, no debe sacar una nueva | Equilibrio |
| S09 y S10 comprueban además, de forma explícita, que se llame a `buscar_ofertas` | Fallos más claros |

Total: 49 casos, 23 comportamientos. Tests: 12, 12, 12 y **59** del agente.

**Resultado del v6** (muestra `--casos R01 S01 S09 S10 S13 S14 --repeticiones 2`): **12/12**. S10 vuelve a
buscar en las dos repeticiones y S13 y S14 responden con las ofertas mostradas, sin buscar: la regla
corrige la interpretación sin hacer buscar cuando no toca. El diagnóstico de interpretación era el correcto.

## 7. Resultado final: evaluación completa del v6

`python -m evaluacion.evaluar gpt-5-mini` (49 casos): **48/49 (98 %)**, coste 0,14 $, 7,0 s por turno.

| Métrica | v3 (gpt-5-mini) | v6 |
| --- | --- | --- |
| Casos correctos | 41/47 (87 %) | **48/49 (98 %)** |
| Recomienda la mejor oferta | 21/23 | **24/24** |
| Refs en el texto | (no se medía) | **0/49** |
| Grupos al 100 % | 2 de 5 | **4 de 5** (seguimiento 13/14) |
| Errores | 0 | 0 |

La regla de interpretación no empeora ningún otro caso. **El único fallo es de la evaluación, no del agente.**
En S14 ("De las que me has dicho, ¿cuál sale antes?") había **dos ofertas que salían a las 07:40**. El agente
las nombró las dos y recomendó la directa ("además de salir a la misma hora, es directa"), una respuesta
correcta y además razonada; la comprobación solo aceptaba una de las dos. Se corrige la comprobación: en un
empate (misma hora o mismo precio) vale cualquiera de las empatadas, con un test que lo cubre.

Con la comprobación corregida, el resultado es **49/49**. Tests: 12, 12, 12 y **60** del agente.

## 8. Mejoras del código tras la evaluación

| Mejora | Qué se ha hecho | Para qué |
| --- | --- | --- |
| `chat()` dividida | `chat()` queda en 3 pasos: `_preparar`, `_ejecutar_bucle` (con `_contar_uso` y `_ejecutar_herramientas`) y `_componer_respuesta`; lo que comparten va en un `_Estado` (dataclass) | Cada función hace una cosa y se lee de arriba abajo; coincide con las tres páginas del diagrama del bucle (`docs/Bucle_del_agente.drawio`) |
| Mercado común | Las tres agencias tenían copiado el mismo mercado simulado (unas 110 líneas). Ahora está una vez en el paquete `agencias/mercado_comun`; cada agencia crea su `Mercado` con su prefijo, factor de precio y tarifas, y conserva su formato y su API | Un cambio en el mercado se hace en un sitio. Se comprobó que las tres agencias devuelven exactamente los mismos datos que antes (comparando sus salidas) |
| ruff | Linter y formateador configurados en `pyproject.toml`; todo el código pasa `ruff check` y `ruff format --check` | Detectar errores sin ejecutar y mantener un estilo uniforme; irá como paso del pipeline |

Ruff encontró 37 avisos: líneas largas, imports desordenados, `raise` dentro de `except` sin `from e` (se perdía
la causa original del error), `zip` sin `strict=True` (si las listas no miden lo mismo, fallaría en silencio) y
un fixture de pytest importado de otro archivo de tests (se movió a `conftest.py`).

## 9. Segunda ejecución del v6 y prompt v7

Tras las mejoras del código, `python -m evaluacion.evaluar gpt-5-mini` sobre el v6: **47/49 (96 %)**, mejor
oferta 23/23, sin errores, 0,14 $. El código nuevo se comporta igual con el modelo real; los dos fallos son del
modelo. La misma versión ha sacado 48 y 47: **una sola ejecución no basta** para juzgar un cambio.

| Caso | Fallo | Causa | Corrección (prompt v7) |
| --- | --- | --- | --- |
| R13 | "Del 20 al 25 de enero" → "esas fechas de 2026 ya han pasado" | El prompt no decía qué año usar si falta; esta vez eligió el actual (en la ejecución anterior acertó) | Regla: una fecha sin año es la próxima vez que llega; si este año ya pasó, el año que viene |
| S10 | "¿Y alguna con ITA Airways?" → responde con las mostradas | La misma ambigüedad de interpretación; con el v6 pasa 4 de 5 veces | Segundo ejemplo con este tipo de frase: "¿Y alguna con Iberia?" → volver a buscar |

Pendiente: comprobar la estabilidad con `--casos R12 R13 S09 S10 S13 S14 --repeticiones 3` (S13 y S14 vigilan
que el ejemplo nuevo no haga buscar cuando el usuario dice "de esas").
