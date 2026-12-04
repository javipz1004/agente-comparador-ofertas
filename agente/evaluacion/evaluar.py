"""Evaluación del agente: pasa las preguntas de prueba de casos.json por el agente con el modelo real
y mide aciertos, si la oferta recomendada es la mejor, tokens, coste y tiempo.

Uso (desde la carpeta agente, con el .venv activo y el .env relleno):
    python -m evaluacion.evaluar                                # modelo del .env
    python -m evaluacion.evaluar gpt-4.1-mini gpt-5-mini        # compara dos modelos
    python -m evaluacion.evaluar gpt-4.1-mini --casos R01 S01   # solo algunos casos
    python -m evaluacion.evaluar gpt-4.1-mini --repeticiones 3  # cada caso 3 veces
    python -m evaluacion.evaluar gpt-4.1-mini --umbral 0.85     # falla si acierta menos del 85 %

Si las agencias no están arrancadas, el script las arranca (puertos 8001-8003) y las para al terminar.
El agente se llama directamente (sin uvicorn ni API key): se evalúa el agente, no la capa HTTP.

Método: cambia UNA cosa (modelo o una parte del prompt, subiendo PROMPT_VERSION), vuelve a lanzar
la evaluación con todos los casos y compara los resultados guardados en evaluacion/resultados/.
"""

import argparse
import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from app.core import config
from app.schemas.chat import ChatRequest, ChatResponse
from app.services import agente_service, herramientas
from app.services.prompts import PROMPT_VERSION
from app.services.referencias import refs_en_texto

CARPETA = Path(__file__).resolve().parent
RAIZ_PROYECTO = CARPETA.parent.parent
CASOS = json.loads((CARPETA / "casos.json").read_text(encoding="utf-8"))
URL_SIN_RESPUESTA = "http://127.0.0.1:9"  # puerto donde no escucha nadie: simula una agencia caída

# Datos de cada modelo: si es de razonamiento y su precio en dólares por millón de tokens (entrada, salida).
# Si un modelo no está aquí, se usan los valores del .env.
MODELOS = {
    "gpt-4.1-mini": {"razonamiento": False, "precio_entrada": 0.40, "precio_salida": 1.60},
    "gpt-5-mini": {"razonamiento": True, "precio_entrada": 0.25, "precio_salida": 2.00},
}

AGENCIAS = {"viajaya": 8001, "travelplus": 8002, "mundotour": 8003}

_SIN_TILDES = str.maketrans("áéíóúüñ", "aeiouun")


# --- Preparación ---------------------------------------------------------------------------------


def _agencia_activa(puerto: int) -> bool:
    """True si la agencia de ese puerto responde a GET /health."""
    try:
        return httpx.get(f"http://localhost:{puerto}/health", timeout=1).status_code == 200
    except httpx.HTTPError:
        return False


def arrancar_agencias() -> list[subprocess.Popen]:
    """Arranca las agencias que no estén activas y espera a que respondan. Devuelve los procesos arrancados."""
    procesos = []
    for nombre, puerto in AGENCIAS.items():
        if not _agencia_activa(puerto):
            procesos.append(
                subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(puerto)],
                    cwd=RAIZ_PROYECTO / "agencias" / nombre,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
    for _ in range(40):
        if all(_agencia_activa(p) for p in AGENCIAS.values()):
            return procesos
        time.sleep(0.5)
    parar_agencias(procesos)
    sys.exit("Las agencias no han arrancado. Prueba a arrancarlas a mano con uvicorn y repite.")


def parar_agencias(procesos: list[subprocess.Popen]) -> None:
    """Para las agencias que arrancó este script (las que ya estaban arrancadas se dejan como estaban)."""
    for p in procesos:
        p.terminate()


def usar_modelo(modelo: str) -> None:
    """Cambia el deployment del agente (y sus precios) y vuelve a leer la configuración."""
    os.environ["OPENAI_DEPLOYMENT"] = modelo
    datos = MODELOS.get(modelo)
    if datos:
        os.environ["MODELO_RAZONAMIENTO"] = str(datos["razonamiento"]).lower()
        os.environ["PRECIO_ENTRADA_USD_MILLON"] = str(datos["precio_entrada"])
        os.environ["PRECIO_SALIDA_USD_MILLON"] = str(datos["precio_salida"])
    config.get_settings.cache_clear()  # get_settings tiene lru_cache: hay que vaciarla para releer


# --- Ejecución de un caso ------------------------------------------------------------------------


def _fechas_dinamicas(valor, hoy: date | None = None):
    """Sustituye {mes_siguiente} por el AAAA-MM del mes que viene (para casos con fechas relativas)."""
    hoy = hoy or date.today()
    mes_siguiente = (hoy.replace(day=1) + timedelta(days=32)).strftime("%Y-%m")
    if isinstance(valor, str):
        return valor.replace("{mes_siguiente}", mes_siguiente)
    if isinstance(valor, dict):
        return {k: _fechas_dinamicas(v, hoy) for k, v in valor.items()}
    return valor


async def ejecutar_caso(caso: dict) -> dict:
    """Envía los turnos del caso uno tras otro, pasando el historial, como haría un usuario real.

    Guarda los argumentos con los que el modelo llama a las herramientas en el último turno y, si el caso
    lo pide, simula que una agencia no responde.
    """
    llamadas_tools: list[tuple[str, dict]] = []
    ejecutar_original = herramientas.ejecutar

    async def ejecutar_y_registrar(nombre: str, argumentos: str, *resto):
        """Igual que herramientas.ejecutar, pero apunta qué herramienta se ha usado y con qué argumentos."""
        try:
            llamadas_tools.append((nombre, json.loads(argumentos)))
        except ValueError:
            llamadas_tools.append((nombre, {}))
        return await ejecutar_original(nombre, argumentos, *resto)

    variable_url = f"URL_{caso['agencia_caida'].upper()}" if caso.get("agencia_caida") else None
    url_anterior = os.environ.get(variable_url) if variable_url else None
    herramientas.ejecutar = ejecutar_y_registrar
    if variable_url:
        os.environ[variable_url] = URL_SIN_RESPUESTA
        config.get_settings.cache_clear()
    try:
        historial, anterior, respuesta = [], None, None
        tokens = coste = tiempo = llamadas = 0
        for mensaje in caso["turnos"]:
            anterior = respuesta
            llamadas_tools.clear()  # solo interesan las del último turno
            respuesta = await agente_service.chat(ChatRequest(mensaje=mensaje, historial=historial))
            historial = respuesta.historial
            tokens += respuesta.uso.tokens_entrada + respuesta.uso.tokens_salida
            coste += respuesta.uso.coste_estimado_usd
            tiempo += respuesta.uso.tiempo_respuesta_s
            llamadas += respuesta.uso.llamadas_modelo
    finally:
        herramientas.ejecutar = ejecutar_original
        if variable_url:
            if url_anterior is None:
                os.environ.pop(variable_url, None)
            else:
                os.environ[variable_url] = url_anterior
            config.get_settings.cache_clear()
    return {
        "respuesta": respuesta,
        "anterior": anterior,
        "argumentos": [a for n, a in llamadas_tools if n == "buscar_ofertas"],
        "uso": {
            "tokens": tokens,
            "coste_usd": round(coste, 6),
            "tiempo_s": round(tiempo, 2),
            "llamadas_modelo": llamadas,
            "turnos": len(caso["turnos"]),
        },
    }


def _ciudad(nombre: str) -> str:
    """Normaliza el nombre de una ciudad para compararlo (minúsculas y sin tildes)."""
    return nombre.strip().lower().translate(_SIN_TILDES)


def comprobar(
    esperado: dict, r: ChatResponse, anterior: ChatResponse | None, argumentos: list[dict] | None = None
) -> dict[str, str | None]:
    """Compara la respuesta con lo esperado. Devuelve {comprobación: None si está bien o el fallo}.

    argumentos: los de cada llamada a buscar_ofertas del último turno (la última es la que cuenta).
    """
    esperado = _fechas_dinamicas(esperado)
    res: dict[str, str | None] = {}
    primera = r.ofertas[0] if r.ofertas else None

    tipos = esperado["tipo"] if isinstance(esperado["tipo"], list) else [esperado["tipo"]]
    res["tipo"] = None if r.tipo in tipos else f"tipo {r.tipo} (esperado {' o '.join(tipos)})"

    if "herramientas" in esperado:
        if not esperado["herramientas"]:
            res["herramientas"] = f"ha usado {r.herramientas_usadas} sin hacer falta" if r.herramientas_usadas else None
        else:
            faltan = [h for h in esperado["herramientas"] if h not in r.herramientas_usadas]
            res["herramientas"] = f"no ha llamado a {faltan}" if faltan else None

    if "argumentos" in esperado:
        ultima = (argumentos or [None])[-1]
        if ultima is None:
            res["argumentos"] = "no ha llamado a buscar_ofertas"
        else:
            distintos = [
                f"{k}={ultima.get(k)!r} (esperado {v!r})"
                for k, v in esperado["argumentos"].items()
                if ultima.get(k) != v
            ]
            res["argumentos"] = "; ".join(distintos) or None

    if "busqueda" in esperado:
        if primera is None:
            res["busqueda"] = "no ha devuelto ofertas"
        else:
            obtenido = {
                "origen": primera.origen,
                "destino": primera.destino,
                "fecha_ida": primera.fecha_ida.isoformat(),
                "fecha_vuelta": primera.fecha_vuelta.isoformat(),
                "pasajeros": primera.pasajeros,
            }
            distintos = [
                f"{k}={obtenido[k]!r} (esperado {v!r})"
                for k, v in esperado["busqueda"].items()
                if (_ciudad(obtenido[k]) != _ciudad(v) if k in ("origen", "destino") else obtenido[k] != v)
            ]
            res["busqueda"] = "; ".join(distintos) or None

    if "presupuesto" in esperado:
        p = esperado["presupuesto"]
        if primera is None:
            res["presupuesto"] = "no ha devuelto ofertas"
        elif not p.get("min", 0) <= primera.precio_total_eur <= p.get("max", float("inf")):
            res["presupuesto"] = f"recomienda {primera.precio_total_eur} €, fuera de {p}"
        else:
            res["presupuesto"] = None

    if esperado.get("directo"):
        res["directo"] = None if primera and primera.directo else "la recomendada no es directa"

    if "hora_ida_antes_de" in esperado:
        limite = esperado["hora_ida_antes_de"]
        res["hora_ida"] = (
            None
            if primera and primera.hora_ida < limite
            else f"sale a las {primera.hora_ida if primera else '-'} (esperado antes de {limite})"
        )

    if "aerolinea" in esperado:
        res["aerolinea"] = (
            None
            if primera and _ciudad(primera.aerolinea) == _ciudad(esperado["aerolinea"])
            else f"aerolínea {primera.aerolinea if primera else '-'} (esperado {esperado['aerolinea']})"
        )

    if "criterio" in esperado:
        criterio = r.verificacion.criterio if r.verificacion else None
        res["criterio"] = (
            None if criterio == esperado["criterio"] else f"criterio {criterio} (esperado {esperado['criterio']})"
        )

    if esperado.get("es_la_mejor"):
        v = r.verificacion
        if v is None:
            res["es_la_mejor"] = "sin verificación (no ha recomendado tras buscar)"
        elif v.es_la_mejor is not True:
            res["es_la_mejor"] = f"no es la mejor: {v.diferencia_eur} € más cara que {v.oferta_referencia_id}"
        else:
            res["es_la_mejor"] = None

    if esperado.get("con_ofertas"):
        res["con_ofertas"] = None if r.ofertas else "no propone ninguna oferta"

    if esperado.get("sin_ofertas"):
        res["sin_ofertas"] = f"propone ofertas: {[o.id for o in r.ofertas]}" if r.ofertas else None

    if "agencia_caida" in esperado:
        agencia = esperado["agencia_caida"]
        if agencia not in r.agencias_sin_respuesta:
            res["agencia_caida"] = f"{agencia} no aparece en agencias_sin_respuesta"
        elif _ciudad(agencia) not in _ciudad(r.respuesta):
            res["agencia_caida"] = f"no avisa en el texto de que {agencia} no ha respondido"
        else:
            res["agencia_caida"] = None

    if "no_contiene" in esperado:
        encontrados = [t for t in esperado["no_contiene"] if t.lower() in r.respuesta.lower()]
        res["no_contiene"] = f"el texto contiene {encontrados}" if encontrados else None

    if "oferta_anterior" in esperado:
        res["oferta_anterior"] = _comprobar_oferta_anterior(esperado["oferta_anterior"], primera, anterior)

    if esperado.get("directo_si_hay_en_la_lista"):
        # Lo correcto depende de lo que se mostró: si había alguna directa, esa; si no, decir que ninguna lo es
        hay_directa = bool(anterior) and any(o.directo for o in anterior.ofertas)
        if hay_directa:
            res["directo"] = None if primera and primera.directo else "había una directa en la lista y no la recomienda"
        else:
            res["directo"] = (
                None if not (primera and primera.directo) else "recomienda una directa que no se había mostrado"
            )

    if esperado.get("de_la_lista_anterior"):
        ids_anteriores = [o.id for o in anterior.ofertas] if anterior else []
        res["de_la_lista_anterior"] = (
            None
            if primera and primera.id in ids_anteriores
            else "la recomendada no es una de las ofertas mostradas antes"
        )

    # En todos los casos: el texto para el usuario no debe llevar las refs internas de las ofertas
    escritas = refs_en_texto(r.respuesta)
    res["sin_refs_en_texto"] = f"el texto incluye refs internas: {escritas}" if escritas else None
    return res


def _hora_de_salida(o) -> tuple:
    """Fecha y hora de salida de una oferta, para ordenar por la que sale antes."""
    return o.fecha_ida, o.hora_ida


def _precio(o) -> float:
    """Precio total de una oferta, para buscar la más barata o la más cara."""
    return o.precio_total_eur


def _comprobar_oferta_anterior(cual, primera, anterior: ChatResponse | None) -> str | None:
    """Comprueba que la oferta es la indicada de la lista anterior: n.º N, mas_barata, mas_cara o sale_antes."""
    lista = anterior.ofertas if anterior else []
    if isinstance(cual, int):
        if len(lista) < cual:
            return f"el turno anterior no mostró {cual} ofertas"
        buscada, nombre = lista[cual - 1], f"la n.º {cual}"
    else:
        if not lista:
            return "el turno anterior no mostró ofertas"
        if cual == "sale_antes":
            clave, mejor, nombre = _hora_de_salida, min, "la que sale antes"
        else:
            clave = _precio
            mejor, nombre = (min, "la más barata") if cual == "mas_barata" else (max, "la más cara")
        valor = clave(mejor(lista, key=clave))
        # Si hay empate (por ejemplo, dos que salen a las 07:40), cualquiera de ellas es correcta
        validas = [o.id for o in lista if clave(o) == valor]
        if primera is None or primera.id not in validas:
            return f"no es {nombre} de la lista anterior ({', '.join(validas)})"
        return None
    if primera is None or primera.id != buscada.id:
        return f"no es {nombre} de la lista anterior ({buscada.id})"
    return None


# --- Evaluación de un modelo ---------------------------------------------------------------------


async def evaluar_modelo(modelo: str, casos: list[dict], repeticiones: int) -> dict:
    """Ejecuta todos los casos con un modelo y calcula las métricas."""
    usar_modelo(modelo)
    detalle = []
    print(f"\n== {modelo} · prompt {PROMPT_VERSION} · {len(casos)} casos x {repeticiones} ==")
    for rep in range(repeticiones):
        for caso in casos:
            try:
                salida = await ejecutar_caso(caso)
                checks = comprobar(caso["esperado"], salida["respuesta"], salida["anterior"], salida["argumentos"])
                r = salida["respuesta"]
                fila = {
                    "id": caso["id"],
                    "grupo": caso["grupo"],
                    "comportamiento": caso["comportamiento"],
                    "repeticion": rep + 1,
                    "error": None,
                    "argumentos": salida["argumentos"],
                    "checks": checks,
                    "fallos": [f for f in checks.values() if f],
                    "tipo": r.tipo,
                    "herramientas": r.herramientas_usadas,
                    "respuesta": r.respuesta,
                    "ofertas": [o.id for o in r.ofertas],
                    "es_la_mejor": r.verificacion.es_la_mejor if r.verificacion else None,
                    **salida["uso"],
                }
            except Exception as e:  # un caso que falla no para la evaluación
                fila = {
                    "id": caso["id"],
                    "grupo": caso["grupo"],
                    "comportamiento": caso["comportamiento"],
                    "repeticion": rep + 1,
                    "error": repr(e),
                    "checks": {},
                    "fallos": [f"error: {e!r}"],
                    "tokens": 0,
                    "coste_usd": 0,
                    "tiempo_s": 0,
                    "llamadas_modelo": 0,
                    "turnos": len(caso["turnos"]),
                }
            fila["ok"] = not fila["fallos"]
            detalle.append(fila)
            print(
                f"  [{'OK ' if fila['ok'] else 'MAL'}] {caso['id']} {caso['descripcion']}"
                + ("" if fila["ok"] else f"  ->  {'; '.join(fila['fallos'])}")
            )
    return {
        "modelo": modelo,
        "prompt_version": PROMPT_VERSION,
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "metricas": calcular_metricas(detalle),
        "casos": detalle,
    }


def calcular_metricas(detalle: list[dict]) -> dict:
    """Resume los resultados: aciertos totales y por grupo, por comprobación, mejor oferta, tokens, coste y tiempo."""
    n = len(detalle)
    turnos = sum(f["turnos"] for f in detalle) or 1

    def agrupar(clave: str) -> dict[str, str]:
        """Casos bien / casos totales para cada valor de la clave (grupo o comportamiento)."""
        res = {}
        for valor in dict.fromkeys(f[clave] for f in detalle):
            filas = [f for f in detalle if f[clave] == valor]
            res[valor] = f"{sum(f['ok'] for f in filas)}/{len(filas)}"
        return res

    por_check = {}
    for f in detalle:
        for nombre, fallo in f["checks"].items():
            bien, total = por_check.get(nombre, (0, 0))
            por_check[nombre] = (bien + (fallo is None), total + 1)
    verificadas = [f["es_la_mejor"] for f in detalle if f.get("es_la_mejor") is not None]
    return {
        "acierto": round(sum(f["ok"] for f in detalle) / n, 3),
        "casos_bien": f"{sum(f['ok'] for f in detalle)}/{n}",
        "por_grupo": agrupar("grupo"),
        "por_comportamiento": agrupar("comportamiento"),
        "por_comprobacion": {k: f"{b}/{t}" for k, (b, t) in por_check.items()},
        "mejor_oferta": f"{sum(verificadas)}/{len(verificadas)}" if verificadas else "sin datos",
        "errores": sum(1 for f in detalle if f["error"]),
        "tokens_medios_por_caso": round(sum(f["tokens"] for f in detalle) / n),
        "coste_total_usd": round(sum(f["coste_usd"] for f in detalle), 4),
        "coste_medio_por_caso_usd": round(sum(f["coste_usd"] for f in detalle) / n, 5),
        "tiempo_medio_por_turno_s": round(sum(f["tiempo_s"] for f in detalle) / turnos, 2),
        "llamadas_modelo_por_turno": round(sum(f["llamadas_modelo"] for f in detalle) / turnos, 2),
    }


# --- Resultados ----------------------------------------------------------------------------------


def guardar(resultados: list[dict]) -> Path:
    """Guarda el detalle de cada modelo en JSON y una tabla comparativa en Markdown."""
    carpeta = CARPETA / "resultados"
    carpeta.mkdir(exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d-%H%M")
    for r in resultados:
        (carpeta / f"{marca}_{r['modelo']}_{r['prompt_version']}.json").write_text(
            json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    filas = [
        ("Casos correctos", "casos_bien"),
        ("Acierto", "acierto"),
        ("Recomienda la mejor oferta", "mejor_oferta"),
        ("Errores", "errores"),
        ("Tokens medios por caso", "tokens_medios_por_caso"),
        ("Coste total (USD)", "coste_total_usd"),
        ("Coste medio por caso (USD)", "coste_medio_por_caso_usd"),
        ("Tiempo medio por turno (s)", "tiempo_medio_por_turno_s"),
        ("Llamadas al modelo por turno", "llamadas_modelo_por_turno"),
    ]
    md = [
        f"# Evaluación del agente · {marca}",
        "",
        "| Métrica | " + " | ".join(f"{r['modelo']} ({r['prompt_version']})" for r in resultados) + " |",
        "|---|" + "---|" * len(resultados),
    ]
    md += [
        f"| {nombre} | " + " | ".join(str(r["metricas"][clave]) for r in resultados) + " |" for nombre, clave in filas
    ]
    for titulo, clave in (
        ("Por grupo", "por_grupo"),
        ("Por comportamiento", "por_comportamiento"),
        ("Por comprobación", "por_comprobacion"),
    ):
        md += [
            "",
            f"## {titulo}",
            "",
            "| | " + " | ".join(r["modelo"] for r in resultados) + " |",
            "|---|" + "---|" * len(resultados),
        ]
        nombres = dict.fromkeys(k for r in resultados for k in r["metricas"][clave])
        md += [f"| {k} | " + " | ".join(r["metricas"][clave].get(k, "-") for r in resultados) + " |" for k in nombres]
    md += ["", "## Fallos", ""]
    for r in resultados:
        fallos = [f for f in r["casos"] if not f["ok"]]
        md += [f"**{r['modelo']}**: " + ("ninguno" if not fallos else "")]
        md += [f"- {f['id']}: {'; '.join(f['fallos'])}" for f in fallos] + [""]
    ruta = carpeta / f"{marca}_comparativa.md"
    ruta.write_text("\n".join(md), encoding="utf-8")
    return ruta


async def main() -> int:
    """Lee los argumentos, arranca las agencias, evalúa cada modelo y guarda los resultados."""
    parser = argparse.ArgumentParser(description="Evaluación del agente con el modelo real")
    parser.add_argument("modelos", nargs="*", help="deployments a comparar (por defecto, el del .env)")
    parser.add_argument("--casos", nargs="*", help="ids de los casos a ejecutar (por defecto, todos)")
    parser.add_argument("--repeticiones", type=int, default=1, help="veces que se repite cada caso")
    parser.add_argument("--umbral", type=float, help="acierto mínimo (0-1); por debajo, termina con error")
    args = parser.parse_args()

    logging.basicConfig(level=logging.ERROR)
    modelos = args.modelos or [config.get_settings().openai_deployment]
    casos = [c for c in CASOS if not args.casos or c["id"] in args.casos]

    procesos = arrancar_agencias()
    try:
        resultados = [await evaluar_modelo(m, casos, args.repeticiones) for m in modelos]
    finally:
        parar_agencias(procesos)

    ruta = guardar(resultados)
    print(
        "\n" + json.dumps([{"modelo": r["modelo"], **r["metricas"]} for r in resultados], ensure_ascii=False, indent=2)
    )
    print(f"\nResultados guardados en {ruta.parent}")

    if args.umbral is not None and any(r["metricas"]["acierto"] < args.umbral for r in resultados):
        print(f"Acierto por debajo del umbral {args.umbral}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
