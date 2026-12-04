"""Acceso a los datos de TravelPlus.

Simula la base de datos de la agencia. Los vuelos, los precios y los ids salen del mercado común
(paquete mercado_comun, compartido por las tres agencias); aquí solo están los datos propios de
TravelPlus (prefijo, factor de precio y tarifas) y su formato de respuesta.
"""

from datetime import date

from mercado_comun import Mercado

AGENCIA = "travelplus"
PREFIJO_ID = "TP-"
FACTOR_AGENCIA = 0.94  # suele ser algo más barata
EUR_A_USD = 1 / 0.92  # publica sus precios en dólares
TARIFAS = [
    {"factor": 1.00, "equipaje": "Personal item only", "cancelacion": "Non-refundable"},
    {"factor": 1.20, "equipaje": "Cabin bag 10 kg", "cancelacion": "Changes allowed for a fee"},
    {
        "factor": 1.50,
        "equipaje": "Cabin bag and 20 kg checked bag",
        "cancelacion": "Free cancellation up to 48 h before",
    },
]

MERCADO = Mercado(agencia=AGENCIA, prefijo_id=PREFIJO_ID, factor_agencia=FACTOR_AGENCIA, tarifas=TARIFAS)


def _leg(vuelo: dict) -> dict:
    """Convierte un vuelo del mercado al tramo de TravelPlus (campos en inglés)."""
    return {
        "from_city": vuelo["origen"],
        "to_city": vuelo["destino"],
        "departure": vuelo["salida"],
        "arrival": vuelo["llegada"],
        "stops": vuelo["escalas"],
    }


def _generar(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int, i: int) -> dict:
    """Oferta número i de una búsqueda, en el formato de TravelPlus (precio por persona en dólares)."""
    p = MERCADO.plan(origen, destino, fecha_ida, fecha_vuelta, personas, i)
    return {
        "offer_id": MERCADO.codificar_id(origen, destino, fecha_ida, fecha_vuelta, personas, i),
        "airline": p["ida"]["aerolinea"],
        "outbound": _leg(p["ida"]),
        "inbound": _leg(p["vuelta"]),
        "passengers": personas,
        "price_per_person": {"amount": round(p["precio_persona_eur"] * EUR_A_USD, 2), "currency": "USD"},
        "baggage": p["tarifa"]["equipaje"],
        "cancellation_policy": p["tarifa"]["cancelacion"],
    }


def buscar(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int) -> list[dict]:
    """Devuelve las 10 ofertas de una búsqueda en el formato de la agencia."""
    return [_generar(origen, destino, fecha_ida, fecha_vuelta, personas, i) for i in range(MERCADO.num_ofertas)]


def obtener(id_oferta: str) -> dict | None:
    """Recalcula una oferta a partir de su id. Devuelve None si el id no es válido."""
    datos = MERCADO.decodificar_id(id_oferta)
    return _generar(*datos) if datos else None
