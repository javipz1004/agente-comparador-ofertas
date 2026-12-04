"""Convierte las respuestas de cada agencia a la oferta común (schemas.oferta.Oferta).

Funciones puras: no llaman a nada externo, así que se prueban sin red ni modelo.
"""

from datetime import date, datetime

from app.core import config
from app.schemas.oferta import Oferta


def _hora(iso: str) -> str:
    """Extrae la hora HH:MM de una fecha ISO."""
    return datetime.fromisoformat(iso).strftime("%H:%M")


def _fecha(iso: str) -> date:
    """Extrae la fecha (sin hora) de una fecha ISO."""
    return datetime.fromisoformat(iso).date()


def desde_viajaya(o: dict) -> Oferta:
    # Precio total en euros; fechas ISO; campos en español
    """Convierte una oferta de ViajaYa a la oferta común (ya viene en euros totales)."""
    return Oferta(
        id=o["id"],
        agencia="ViajaYa",
        aerolinea=o["aerolinea"],
        origen=o["ida"]["origen"],
        destino=o["ida"]["destino"],
        fecha_ida=_fecha(o["ida"]["salida"]),
        hora_ida=_hora(o["ida"]["salida"]),
        fecha_vuelta=_fecha(o["vuelta"]["salida"]),
        hora_vuelta=_hora(o["vuelta"]["salida"]),
        directo=o["ida"]["escalas"] == 0 and o["vuelta"]["escalas"] == 0,
        pasajeros=o["pasajeros"],
        precio_total_eur=round(o["precio_total_eur"], 2),
        equipaje=o.get("equipaje"),
        cancelacion=o.get("cancelacion"),
    )


def desde_travelplus(o: dict) -> Oferta:
    # Precio POR PERSONA y en DÓLARES: se multiplica por pasajeros y se convierte a euros
    """Convierte una oferta de TravelPlus a la oferta común (de dólares por persona a euros totales)."""
    precio = o["price_per_person"]
    total = precio["amount"] * o["passengers"]
    if precio["currency"] == "USD":
        total *= config.get_settings().tipo_cambio_usd_eur
    return Oferta(
        id=o["offer_id"],
        agencia="TravelPlus",
        aerolinea=o["airline"],
        origen=o["outbound"]["from_city"],
        destino=o["outbound"]["to_city"],
        fecha_ida=_fecha(o["outbound"]["departure"]),
        hora_ida=_hora(o["outbound"]["departure"]),
        fecha_vuelta=_fecha(o["inbound"]["departure"]),
        hora_vuelta=_hora(o["inbound"]["departure"]),
        directo=o["outbound"]["stops"] == 0 and o["inbound"]["stops"] == 0,
        pasajeros=o["passengers"],
        precio_total_eur=round(total, 2),
        equipaje=o.get("baggage"),
        cancelacion=o.get("cancellation_policy"),
    )


def desde_mundotour(o: dict) -> Oferta:
    # Estructura plana, fechas dd/mm/aaaa y precio total en CÉNTIMOS
    """Convierte una oferta de MundoTour a la oferta común (de céntimos y fechas dd/mm/aaaa)."""
    origen, destino = o["ruta"].split("-", 1)
    equipaje = o.get("equipaje_incluido")
    return Oferta(
        id=o["codigo"],
        agencia="MundoTour",
        aerolinea=o["compania"],
        origen=origen,
        destino=destino,
        fecha_ida=datetime.strptime(o["ida_fecha"], "%d/%m/%Y").date(),
        hora_ida=o["ida_hora"],
        fecha_vuelta=datetime.strptime(o["vuelta_fecha"], "%d/%m/%Y").date(),
        hora_vuelta=o["vuelta_hora"],
        directo=o["directo"],
        pasajeros=o["num_pasajeros"],
        precio_total_eur=round(o["importe_centimos"] / 100, 2),
        equipaje=", ".join(equipaje) if equipaje else None,
        cancelacion=o.get("condiciones_cancelacion"),
    )


NORMALIZADORES = {"ViajaYa": desde_viajaya, "TravelPlus": desde_travelplus, "MundoTour": desde_mundotour}


def normalizar(agencia: str, oferta: dict) -> Oferta:
    """Elige el conversor de la agencia y devuelve la oferta en el formato común."""
    return NORMALIZADORES[agencia](oferta)
