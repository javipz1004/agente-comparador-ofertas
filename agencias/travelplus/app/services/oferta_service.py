"""Lógica de negocio de las ofertas de TravelPlus: reglas y validaciones.

No sabe nada de HTTP: lanza sus propias excepciones y el router las traduce.
"""

from datetime import date

from app.repositories import oferta_repository
from app.schemas.oferta import DetalleOferta, Oferta


class FechasInvalidasError(Exception):
    """La fecha de vuelta es anterior a la de ida."""


class OfertaNoEncontradaError(Exception):
    """El id no corresponde a ninguna oferta."""


def buscar_ofertas(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int) -> list[Oferta]:
    """Valida las fechas, pide las ofertas al repositorio y las devuelve como esquemas Pydantic."""
    if fecha_vuelta < fecha_ida:
        raise FechasInvalidasError("La fecha de vuelta no puede ser anterior a la de ida")
    datos = oferta_repository.buscar(origen, destino, fecha_ida, fecha_vuelta, personas)
    return [Oferta(**d) for d in datos]


def obtener_detalle(id_oferta: str) -> DetalleOferta:
    """Devuelve el detalle de una oferta o lanza OfertaNoEncontradaError si el id no existe."""
    datos = oferta_repository.obtener(id_oferta)
    if datos is None:
        raise OfertaNoEncontradaError(f"No existe la oferta {id_oferta}")
    return DetalleOferta(**datos)
