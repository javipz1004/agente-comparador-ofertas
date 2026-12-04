"""Esquemas de TravelPlus: campos en inglés, precio por persona y en dólares."""

from datetime import datetime

from pydantic import BaseModel


class Price(BaseModel):
    """Precio de TravelPlus: importe por persona y moneda."""

    amount: float
    currency: str


class Leg(BaseModel):
    """Un trayecto (ida o vuelta) de TravelPlus."""

    from_city: str
    to_city: str
    departure: datetime
    arrival: datetime
    stops: int


class Oferta(BaseModel):
    """Oferta tal como la devuelve GET /ofertas, en el formato propio de la agencia."""

    offer_id: str
    airline: str
    outbound: Leg
    inbound: Leg
    passengers: int
    price_per_person: Price


class DetalleOferta(Oferta):
    """Oferta con su detalle (equipaje y cancelación), para GET /ofertas/{id}."""

    baggage: str
    cancellation_policy: str
