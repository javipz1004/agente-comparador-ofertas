"""Acceso a los datos de ViajaYa.

Simula la base de datos de la agencia. Los vuelos, los precios y los ids salen del mercado común
(paquete mercado_comun, compartido por las tres agencias); aquí solo están los datos propios de
ViajaYa (prefijo, factor de precio y tarifas) y su formato de respuesta.
"""

from datetime import date

from mercado_comun import Mercado

AGENCIA = "viajaya"
PREFIJO_ID = "VY-"
FACTOR_AGENCIA = 1.00  # precio de referencia
TARIFAS = [
    {"factor": 1.00, "equipaje": "Solo artículo personal", "cancelacion": "No reembolsable"},
    {"factor": 1.22, "equipaje": "Maleta de cabina incluida", "cancelacion": "Cambios con cargo de 40 €"},
    {"factor": 1.45, "equipaje": "Cabina y maleta facturada de 23 kg", "cancelacion": "Gratuita hasta 24 h antes"},
]

MERCADO = Mercado(agencia=AGENCIA, prefijo_id=PREFIJO_ID, factor_agencia=FACTOR_AGENCIA, tarifas=TARIFAS)


def _tramo(vuelo: dict) -> dict:
    """Convierte un vuelo del mercado al tramo de ViajaYa (origen, destino, salida, llegada, escalas)."""
    return {
        "origen": vuelo["origen"],
        "destino": vuelo["destino"],
        "salida": vuelo["salida"],
        "llegada": vuelo["llegada"],
        "escalas": vuelo["escalas"],
    }


def _generar(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int, i: int) -> dict:
    """Oferta número i de una búsqueda, en el formato de ViajaYa (precio total en euros)."""
    p = MERCADO.plan(origen, destino, fecha_ida, fecha_vuelta, personas, i)
    return {
        "id": MERCADO.codificar_id(origen, destino, fecha_ida, fecha_vuelta, personas, i),
        "aerolinea": p["ida"]["aerolinea"],
        "ida": _tramo(p["ida"]),
        "vuelta": _tramo(p["vuelta"]),
        "pasajeros": personas,
        "precio_total_eur": round(p["precio_persona_eur"] * personas, 2),
        "equipaje": p["tarifa"]["equipaje"],
        "cancelacion": p["tarifa"]["cancelacion"],
    }


def buscar(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int) -> list[dict]:
    """Devuelve las 10 ofertas de una búsqueda en el formato de la agencia."""
    return [_generar(origen, destino, fecha_ida, fecha_vuelta, personas, i) for i in range(MERCADO.num_ofertas)]


def obtener(id_oferta: str) -> dict | None:
    """Recalcula una oferta a partir de su id. Devuelve None si el id no es válido."""
    datos = MERCADO.decodificar_id(id_oferta)
    return _generar(*datos) if datos else None
