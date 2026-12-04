"""Oferta normalizada: el formato común al que se convierten las tres agencias."""

from datetime import date

from pydantic import BaseModel


class Oferta(BaseModel):
    """Oferta normalizada: el formato común de las tres agencias, con el precio total en euros."""

    id: str
    agencia: str
    aerolinea: str
    origen: str
    destino: str
    fecha_ida: date
    hora_ida: str  # "HH:MM"
    fecha_vuelta: date
    hora_vuelta: str
    directo: bool  # True si ni la ida ni la vuelta tienen escalas
    pasajeros: int
    precio_total_eur: float
    # False si es una alternativa con otras fechas o con otro destino
    coincide_con_busqueda: bool = True
    # Solo vienen en el detalle de una oferta
    equipaje: str | None = None
    cancelacion: str | None = None
