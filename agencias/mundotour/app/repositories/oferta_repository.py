"""Acceso a los datos de MundoTour.

Simula la base de datos de la agencia. Los vuelos, los precios y los ids salen del mercado común
(paquete mercado_comun, compartido por las tres agencias); aquí solo están los datos propios de
MundoTour (prefijo, factor de precio y tarifas) y su formato de respuesta.
"""

from datetime import date

from mercado_comun import Mercado

AGENCIA = "mundotour"
PREFIJO_ID = "MT-"
FACTOR_AGENCIA = 1.06  # suele ser algo más cara
TARIFAS = [
    {"factor": 1.00, "equipaje": ["mochila"], "cancelacion": "Sin reembolso"},
    {
        "factor": 1.18,
        "equipaje": ["mochila", "maleta de cabina"],
        "cancelacion": "Cambios con cargo de 30 €; sin reembolso",
    },
    {
        "factor": 1.40,
        "equipaje": ["mochila", "maleta de cabina", "maleta facturada 20 kg"],
        "cancelacion": "Reembolso del 80 % hasta 7 días antes",
    },
]

MERCADO = Mercado(agencia=AGENCIA, prefijo_id=PREFIJO_ID, factor_agencia=FACTOR_AGENCIA, tarifas=TARIFAS)


def _generar(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int, i: int) -> dict:
    """Oferta número i de una búsqueda, en el formato de MundoTour (plano, fechas dd/mm/aaaa, céntimos)."""
    p = MERCADO.plan(origen, destino, fecha_ida, fecha_vuelta, personas, i)
    ida, vuelta = p["ida"], p["vuelta"]
    return {
        "codigo": MERCADO.codificar_id(origen, destino, fecha_ida, fecha_vuelta, personas, i),
        "compania": ida["aerolinea"],
        "ruta": f"{ida['origen']}-{ida['destino']}",
        "ida_fecha": f"{ida['salida']:%d/%m/%Y}",
        "ida_hora": f"{ida['salida']:%H:%M}",
        "vuelta_fecha": f"{vuelta['salida']:%d/%m/%Y}",
        "vuelta_hora": f"{vuelta['salida']:%H:%M}",
        "directo": ida["escalas"] == 0 and vuelta["escalas"] == 0,
        "num_pasajeros": personas,
        "importe_centimos": round(p["precio_persona_eur"] * personas * 100),
        "equipaje_incluido": p["tarifa"]["equipaje"],
        "condiciones_cancelacion": p["tarifa"]["cancelacion"],
    }


def buscar(origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int) -> list[dict]:
    """Devuelve las 10 ofertas de una búsqueda en el formato de la agencia."""
    return [_generar(origen, destino, fecha_ida, fecha_vuelta, personas, i) for i in range(MERCADO.num_ofertas)]


def obtener(id_oferta: str) -> dict | None:
    """Recalcula una oferta a partir de su id. Devuelve None si el id no es válido."""
    datos = MERCADO.decodificar_id(id_oferta)
    return _generar(*datos) if datos else None
