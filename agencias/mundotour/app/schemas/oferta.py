"""Esquemas de MundoTour: estructura plana, fechas dd/mm/aaaa y precio en céntimos."""

from pydantic import BaseModel


class Oferta(BaseModel):
    """Oferta tal como la devuelve GET /ofertas, en el formato propio de la agencia."""

    codigo: str
    compania: str
    ruta: str  # "Madrid-Roma"
    ida_fecha: str  # "10/03/2027"
    ida_hora: str
    vuelta_fecha: str
    vuelta_hora: str
    directo: bool
    num_pasajeros: int
    importe_centimos: int  # total, en céntimos de euro


class DetalleOferta(Oferta):
    """Oferta con su detalle (equipaje y cancelación), para GET /ofertas/{id}."""

    equipaje_incluido: list[str]
    condiciones_cancelacion: str
