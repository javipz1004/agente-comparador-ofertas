"""Esquemas de ViajaYa: campos en español, precio total en euros, fechas ISO."""

from datetime import datetime

from pydantic import BaseModel


class Tramo(BaseModel):
    """Un trayecto (ida o vuelta) de ViajaYa."""

    origen: str
    destino: str
    salida: datetime
    llegada: datetime
    escalas: int


class Oferta(BaseModel):
    """Oferta tal como la devuelve GET /ofertas, en el formato propio de la agencia."""

    id: str
    aerolinea: str
    ida: Tramo
    vuelta: Tramo
    pasajeros: int
    precio_total_eur: float


class DetalleOferta(Oferta):
    """Oferta con su detalle (equipaje y cancelación), para GET /ofertas/{id}."""

    equipaje: str
    cancelacion: str
