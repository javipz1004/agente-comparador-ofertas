"""Bucle del agente: el modelo decide qué herramienta usar, el código la ejecuta y le devuelve
el resultado, hasta que el modelo da la respuesta final."""

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

from openai import BadRequestError, OpenAIError

from app.core import config, telemetria
from app.repositories import modelo_repository
from app.schemas.chat import ChatRequest, ChatResponse, Mensaje, Uso, Verificacion
from app.schemas.oferta import Oferta
from app.schemas.respuesta_modelo import RespuestaModelo
from app.services import herramientas, referencias
from app.services.prompts import PROMPT_VERSION, construir_instrucciones

log = logging.getLogger("agente")


class ModeloNoDisponibleError(Exception):
    """Azure OpenAI no responde o devuelve un error."""


MENSAJE_FILTRADO = (
    "No puedo ayudarte con esa petición. Puedo buscar y comparar vuelos: dime origen, destino, "
    "fechas de ida y vuelta y número de personas."
)


def _es_filtro_de_contenido(e: BadRequestError) -> bool:
    """True si Azure OpenAI ha bloqueado la petición con su filtro de contenido (por ejemplo, un intento
    de prompt injection). No es un fallo del servicio: se responde al usuario como fuera de ámbito."""
    return getattr(e, "code", None) == "content_filter" or "content management policy" in str(e)


def _resumen_oferta(n: int, o: Oferta) -> dict:
    """Resume una oferta (con su número de orden) para enseñársela al modelo en el historial."""
    return {
        "n": n,
        "ref": referencias.referencia(o.id),
        "agencia": o.agencia,
        "aerolinea": o.aerolinea,
        "origen": o.origen,
        "destino": o.destino,
        "ida": f"{o.fecha_ida} {o.hora_ida}",
        "vuelta": f"{o.fecha_vuelta} {o.hora_vuelta}",
        "directo": o.directo,
        "pasajeros": o.pasajeros,
        "precio_total_eur": o.precio_total_eur,
        "coincide_con_busqueda": o.coincide_con_busqueda,
    }


def _mensaje_a_entrada(m: Mensaje) -> dict:
    """Convierte un mensaje del historial al formato de la Responses API."""
    if m.rol == "usuario":
        return {"role": "user", "content": m.contenido}
    contenido = m.contenido
    if m.ofertas:
        lista = [_resumen_oferta(n, o) for n, o in enumerate(m.ofertas, start=1)]
        contenido += "\n\n[Ofertas mostradas, en este orden]\n" + json.dumps(lista, ensure_ascii=False)
    return {"role": "assistant", "content": contenido}


def _ofertas_del_resultado(resultado: dict) -> list[Oferta]:
    """Reúne todas las ofertas que devolvió una herramienta (exactas, cercanas, alternativas y detalle)."""
    ofertas = (
        list(resultado.get("ofertas", []))
        + list(resultado.get("ofertas_mas_cercanas_fuera_de_presupuesto", []))
        + list(resultado.get("alternativas_otras_fechas_o_destinos", []))
    )
    if isinstance(resultado.get("oferta"), Oferta):
        ofertas.append(resultado["oferta"])
    return ofertas


def _verificar(final: RespuestaModelo, ofertas: list[Oferta], candidatas: list[Oferta] | None) -> Verificacion | None:
    """Comprueba en Python si la oferta recomendada es la mejor según el criterio que declara el modelo."""
    if final.tipo != "recomendacion" or not ofertas or candidatas is None or final.criterio == "ninguno":
        return None
    recomendada = ofertas[0]
    if final.criterio == "mas_barata":
        referencia = candidatas[0] if candidatas else None
    elif final.criterio == "mas_barata_directa":
        referencia = next((o for o in candidatas if o.directo), None)
    else:
        referencia = None
    if not recomendada.coincide_con_busqueda:
        es_la_mejor = False  # recomendar otras fechas u otro destino no cumple lo pedido
    elif final.criterio == "otro" or referencia is None:
        es_la_mejor = None  # no se puede comprobar en código
    else:
        es_la_mejor = recomendada.id == referencia.id or recomendada.precio_total_eur <= referencia.precio_total_eur
    return Verificacion(
        criterio=final.criterio,
        oferta_recomendada_id=recomendada.id,
        oferta_referencia_id=referencia.id if referencia else None,
        es_la_mejor=es_la_mejor,
        diferencia_eur=round(recomendada.precio_total_eur - referencia.precio_total_eur, 2) if referencia else None,
        ofertas_comparadas=len(candidatas),
        motivo=final.motivo_criterio,
    )


def _coste_usd(tokens_entrada: int, tokens_salida: int) -> float:
    """Calcula el coste estimado en dólares a partir de los tokens y los precios configurados."""
    ajustes = config.get_settings()
    return round(
        tokens_entrada / 1e6 * ajustes.precio_entrada_usd_millon
        + tokens_salida / 1e6 * ajustes.precio_salida_usd_millon,
        6,
    )


@dataclass
class _Estado:
    """Lo que el código va sabiendo durante una petición, mientras el modelo y las herramientas trabajan."""

    entrada: list  # conversación que se envía al modelo (crece en cada vuelta)
    vistas: dict[str, Oferta]  # ofertas que el modelo ha podido ver: las únicas que se pueden devolver
    candidatas: list[Oferta] | None = None  # exactas en presupuesto de la última búsqueda (para verificar)
    herramientas_usadas: list[str] = field(default_factory=list)
    sin_respuesta: set[str] = field(default_factory=set)
    tokens: dict[str, int] = field(default_factory=lambda: {"entrada": 0, "cacheados": 0, "salida": 0})
    llamadas: int = 0


async def chat(peticion: ChatRequest) -> ChatResponse:
    """Atiende una petición de /chat: prepara la conversación, ejecuta el bucle y compone la respuesta."""
    inicio = time.perf_counter()
    ajustes = config.get_settings()
    historial = peticion.historial[-ajustes.max_mensajes_historial :]  # solo los más recientes
    estado = _preparar(historial, peticion.mensaje)
    final = await _ejecutar_bucle(estado, ajustes.max_iteraciones)
    return _componer_respuesta(final, estado, historial, peticion.mensaje, inicio)


def _preparar(historial: list[Mensaje], mensaje: str) -> _Estado:
    """Antes del bucle: la conversación en el formato del modelo y las ofertas que ya se mostraron."""
    entrada = [_mensaje_a_entrada(m) for m in historial]
    entrada.append({"role": "user", "content": mensaje})
    return _Estado(entrada=entrada, vistas={o.id: o for m in historial for o in m.ofertas})


async def _ejecutar_bucle(estado: _Estado, max_iteraciones: int) -> RespuestaModelo:
    """El bucle: el modelo decide qué herramienta usar, el código la ejecuta y le devuelve el resultado,
    hasta que el modelo da la respuesta final o se agotan las vueltas."""
    for _ in range(max_iteraciones):
        try:
            resp = await modelo_repository.llamar(
                construir_instrucciones(), estado.entrada, herramientas.TOOLS, RespuestaModelo
            )
        except BadRequestError as e:
            if not _es_filtro_de_contenido(e):
                log.error("Error al llamar al modelo: %r", e)
                raise ModeloNoDisponibleError("El modelo no está disponible en este momento") from e
            log.warning("Petición bloqueada por el filtro de contenido de Azure OpenAI")
            return RespuestaModelo(
                tipo="fuera_de_ambito",
                mensaje=MENSAJE_FILTRADO,
                refs_ofertas=[],
                criterio="ninguno",
                motivo_criterio="",
            )
        except OpenAIError as e:
            log.error("Error al llamar al modelo: %r", e)
            raise ModeloNoDisponibleError("El modelo no está disponible en este momento") from e
        _contar_uso(estado, resp)

        estado.entrada += resp.output  # incluye las llamadas a herramientas (y el razonamiento en gpt-5)
        llamadas_tools = [item for item in resp.output if item.type == "function_call"]
        if not llamadas_tools:
            return resp.output_parsed
        await _ejecutar_herramientas(estado, llamadas_tools)

    return RespuestaModelo(
        tipo="pregunta",
        refs_ofertas=[],
        criterio="ninguno",
        motivo_criterio="",
        mensaje="No he podido completar la búsqueda. ¿Puedes repetir la petición con "
        "origen, destino, fechas de ida y vuelta y número de personas?",
    )


def _contar_uso(estado: _Estado, resp) -> None:
    """Suma la llamada y sus tokens (entrada, salida y cacheados) a las métricas de la petición."""
    estado.llamadas += 1
    estado.tokens["entrada"] += resp.usage.input_tokens
    estado.tokens["salida"] += resp.usage.output_tokens
    detalles = getattr(resp.usage, "input_tokens_details", None)
    estado.tokens["cacheados"] += (getattr(detalles, "cached_tokens", 0) or 0) if detalles else 0


async def _ejecutar_herramientas(estado: _Estado, llamadas_tools: list) -> None:
    """Ejecuta a la vez todas las herramientas que ha pedido el modelo y añade sus resultados a la conversación."""
    refs = referencias.tabla(estado.vistas)
    resultados = await asyncio.gather(*(herramientas.ejecutar(c.name, c.arguments, refs) for c in llamadas_tools))
    for c, (resultado, resultado_json) in zip(llamadas_tools, resultados, strict=True):
        estado.herramientas_usadas.append(c.name)
        estado.sin_respuesta.update(resultado.get("agencias_sin_respuesta", []))
        estado.vistas.update({o.id: o for o in _ofertas_del_resultado(resultado)})
        if "_candidatas" in resultado:
            estado.candidatas = resultado["_candidatas"]
        estado.entrada.append({"type": "function_call_output", "call_id": c.call_id, "output": resultado_json})


def _componer_respuesta(
    final: RespuestaModelo, estado: _Estado, historial: list[Mensaje], mensaje: str, inicio: float
) -> ChatResponse:
    """Después del bucle: comprueba lo que ha dicho el modelo, mide, registra y monta la respuesta."""
    ajustes = config.get_settings()

    # Las refs se traducen a ids y solo se devuelven ofertas que existen de verdad
    refs = referencias.tabla(estado.vistas)
    ids = [referencias.a_id(r, refs) for r in final.refs_ofertas]
    ofertas = [estado.vistas[i] for i in ids if i in estado.vistas]
    inventados = [i for i in ids if i not in estado.vistas]
    if inventados:
        log.warning("El modelo mencionó ofertas que no existen: %s", inventados)

    # Las refs son internas: si el modelo las escribe en el texto, se registra para detectarlo
    refs_escritas = referencias.refs_en_texto(final.mensaje)
    if refs_escritas:
        log.warning("El modelo ha escrito refs internas en el texto: %s", refs_escritas)

    verificacion = _verificar(final, ofertas, estado.candidatas)
    if verificacion and verificacion.es_la_mejor is False:
        log.warning("La oferta recomendada no es la mejor según su criterio: %s", verificacion.model_dump())

    uso = Uso(
        tokens_entrada=estado.tokens["entrada"],
        tokens_entrada_cacheados=estado.tokens["cacheados"],
        tokens_salida=estado.tokens["salida"],
        coste_estimado_usd=_coste_usd(estado.tokens["entrada"], estado.tokens["salida"]),
        tiempo_respuesta_s=round(time.perf_counter() - inicio, 2),
        llamadas_modelo=estado.llamadas,
    )

    # Registro de cada petición (en Azure lo recoge Log Analytics)
    log.info(
        json.dumps(
            {
                "evento": "chat",
                "tipo": final.tipo,
                "herramientas": estado.herramientas_usadas,
                "agencias_sin_respuesta": sorted(estado.sin_respuesta),
                "ids_inventados": inventados,
                "refs_en_texto": refs_escritas,
                "es_la_mejor": verificacion.es_la_mejor if verificacion else None,
                "modelo": ajustes.openai_deployment,
                "prompt_version": PROMPT_VERSION,
                **uso.model_dump(),
            },
            ensure_ascii=False,
        )
    )

    telemetria.registrar_respuesta(
        tipo=final.tipo,
        modelo=ajustes.openai_deployment,
        tokens_entrada=uso.tokens_entrada,
        tokens_salida=uso.tokens_salida,
        coste_usd=uso.coste_estimado_usd,
        tiempo_s=uso.tiempo_respuesta_s,
        llamadas_modelo=uso.llamadas_modelo,
        agencias_sin_respuesta=sorted(estado.sin_respuesta),
        es_la_mejor=verificacion.es_la_mejor if verificacion else None,
    )

    nuevo_historial = historial + [
        Mensaje(rol="usuario", contenido=mensaje),
        Mensaje(rol="asistente", contenido=final.mensaje, ofertas=ofertas),
    ]
    return ChatResponse(
        tipo=final.tipo,
        respuesta=final.mensaje,
        ofertas=ofertas,
        agencias_sin_respuesta=sorted(estado.sin_respuesta),
        herramientas_usadas=estado.herramientas_usadas,
        modelo=ajustes.openai_deployment,
        uso=uso,
        verificacion=verificacion,
        historial=nuevo_historial[-ajustes.max_mensajes_historial :],
    )
