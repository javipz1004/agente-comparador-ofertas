"""Búsqueda y detalle de ofertas: consulta las agencias, normaliza, filtra y ordena.

Todo lo determinista del agente está aquí, en Python: el modelo solo decide cuándo
buscar y con qué datos, y redacta la respuesta.
"""

import asyncio
import logging
from datetime import date

from app.core import config
from app.core.config import PREFIJOS_ID
from app.repositories import agencias_repository
from app.schemas.oferta import Oferta
from app.services.normalizacion import normalizar

log = logging.getLogger("agente")


class DatosBusquedaInvalidosError(Exception):
    """Los datos de la búsqueda no son válidos (fechas, personas o presupuesto)."""


class OfertaNoEncontradaError(Exception):
    """El id no corresponde a ninguna oferta."""


class AgenciaNoDisponibleError(Exception):
    """La agencia de la oferta no responde."""


def _misma_ciudad(a: str, b: str) -> bool:
    """Compara dos nombres de ciudad sin tener en cuenta mayúsculas ni espacios."""
    return a.strip().casefold() == b.strip().casefold()


async def _buscar_en_agencia(agencia: str, params: dict) -> list[Oferta]:
    """Busca en una agencia, normaliza sus ofertas y marca si coinciden con lo pedido o son alternativas."""
    datos = await agencias_repository.buscar(agencia, params)
    ofertas = []
    for crudo in datos:
        o = normalizar(agencia, crudo)
        # Las agencias pueden devolver alternativas con otras fechas o con un destino cercano
        coincide = (
            _misma_ciudad(o.origen, params["origen"])
            and _misma_ciudad(o.destino, params["destino"])
            and o.fecha_ida.isoformat() == params["fecha_ida"]
            and o.fecha_vuelta.isoformat() == params["fecha_vuelta"]
        )
        ofertas.append(o.model_copy(update={"coincide_con_busqueda": coincide}))
    return ofertas


def _distancia_al_rango(precio: float, minimo: float | None, maximo: float | None) -> float:
    """Cuántos euros se aleja un precio del rango de presupuesto (0 si está dentro)."""
    if minimo is not None and precio < minimo:
        return minimo - precio
    if maximo is not None and precio > maximo:
        return precio - maximo
    return 0.0


async def buscar_ofertas(
    origen: str,
    destino: str,
    fecha_ida: date,
    fecha_vuelta: date,
    personas: int,
    presupuesto_min: float | None = None,
    presupuesto_max: float | None = None,
) -> dict:
    """Herramienta buscar_ofertas: valida, consulta las 3 agencias en paralelo, filtra, ordena y separa alternativas."""
    if fecha_ida < date.today():
        raise DatosBusquedaInvalidosError("La fecha de ida ya ha pasado")
    if fecha_vuelta < fecha_ida:
        raise DatosBusquedaInvalidosError("La fecha de vuelta es anterior a la de ida")
    if personas < 1 or personas > 9:
        raise DatosBusquedaInvalidosError("El número de personas debe estar entre 1 y 9")
    if presupuesto_min is not None and presupuesto_max is not None and presupuesto_min > presupuesto_max:
        raise DatosBusquedaInvalidosError("El presupuesto mínimo es mayor que el máximo")

    params = {
        "origen": origen,
        "destino": destino,
        "fecha_ida": fecha_ida.isoformat(),
        "fecha_vuelta": fecha_vuelta.isoformat(),
        "personas": personas,
    }

    # Las tres agencias en paralelo; si una falla o tarda más del timeout, se sigue con el resto
    ajustes = config.get_settings()
    agencias = list(ajustes.agencias)
    resultados = await asyncio.gather(*(_buscar_en_agencia(a, params) for a in agencias), return_exceptions=True)
    ofertas, sin_respuesta = [], []
    for agencia, resultado in zip(agencias, resultados, strict=True):
        if isinstance(resultado, Exception):
            log.warning("Agencia %s sin respuesta: %r", agencia, resultado)
            sin_respuesta.append(agencia)
        else:
            ofertas.extend(resultado)

    def en_rango(o: Oferta) -> bool:
        """Indica si el precio de la oferta está dentro del presupuesto."""
        return _distancia_al_rango(o.precio_total_eur, presupuesto_min, presupuesto_max) == 0

    ofertas.sort(key=lambda o: o.precio_total_eur)
    exactas = [o for o in ofertas if o.coincide_con_busqueda]
    alternativas = [o for o in ofertas if not o.coincide_con_busqueda and en_rango(o)]
    en_presupuesto = [o for o in exactas if en_rango(o)]
    cercanas = []
    if not en_presupuesto and exactas:
        cercanas = sorted(
            exactas, key=lambda o: _distancia_al_rango(o.precio_total_eur, presupuesto_min, presupuesto_max)
        )[: ajustes.max_ofertas_cercanas]
    directas = [o for o in en_presupuesto if o.directo]
    return {
        "ofertas": en_presupuesto[: ajustes.max_ofertas_al_modelo],
        "mas_barata_directa": directas[0] if directas else None,
        "total_en_presupuesto": len(en_presupuesto),
        "ofertas_mas_cercanas_fuera_de_presupuesto": cercanas,
        "alternativas_otras_fechas_o_destinos": alternativas[: ajustes.max_alternativas],
        "agencias_sin_respuesta": sin_respuesta,
        # Todas las exactas dentro del presupuesto: no se envían al modelo, sirven para la verificación
        "_candidatas": en_presupuesto,
    }


async def detalle_oferta(id_oferta: str) -> Oferta:
    """Herramienta detalle_oferta: averigua la agencia por el prefijo del id y pide el detalle normalizado."""
    agencia = next((a for prefijo, a in PREFIJOS_ID.items() if id_oferta.startswith(prefijo)), None)
    if agencia is None:
        raise OfertaNoEncontradaError(f"El id {id_oferta} no corresponde a ninguna agencia")
    try:
        datos = await agencias_repository.detalle(agencia, id_oferta)
    except Exception as e:
        log.warning("Agencia %s sin respuesta al pedir detalle: %r", agencia, e)
        raise AgenciaNoDisponibleError(f"{agencia} no responde en este momento") from e
    if datos is None:
        raise OfertaNoEncontradaError(f"No existe la oferta {id_oferta}")
    return normalizar(agencia, datos)
