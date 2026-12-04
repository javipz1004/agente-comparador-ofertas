"""Mercado de vuelos simulado, común a las tres agencias.

Antes estaba copiado en el repositorio de cada agencia. Ahora vive aquí una sola vez y cada agencia
crea su propio Mercado con sus datos (nombre, prefijo de los ids, factor de precio y tarifas). Cada
agencia sigue siendo una API independiente: este paquete no tiene endpoints ni estado, solo genera datos.

- Los vuelos de cada ruta y día son los mismos en todas las agencias (como en la realidad: varias
  agencias venden el mismo vuelo); lo que cambia entre agencias es sobre todo el precio.
- Determinista: la misma búsqueda devuelve siempre las mismas ofertas (tests y evaluación reproducibles).
- De las 10 ofertas, 7 u 8 son exactamente lo buscado y 2 o 3 son alternativas con otras fechas o con
  un destino cercano.
- Ids autocontenidos: el id lleva dentro la búsqueda y la posición, así que el detalle se recalcula sin
  guardar nada (funciona tras un reinicio o con varias réplicas).
"""

import base64
import hashlib
from datetime import date, datetime, time, timedelta

AEROLINEAS = ["Iberia", "Vueling", "Air Europa", "Ryanair", "ITA Airways", "Volotea"]
FACTOR_AEROLINEA = {
    "Iberia": 1.15,
    "Vueling": 0.95,
    "Air Europa": 1.05,
    "Ryanair": 0.80,
    "ITA Airways": 1.10,
    "Volotea": 0.85,
}
HORAS = ["06:15", "07:40", "09:10", "11:35", "13:50", "16:20", "18:45", "21:05"]
VUELOS_POR_DIA = 6
# Destinos cercanos para las ofertas alternativas (claves en minúsculas y sin tildes)
CERCANAS = {
    "roma": ["Nápoles", "Pisa"],
    "paris": ["Bruselas", "Lyon"],
    "londres": ["Mánchester", "Bristol"],
    "lisboa": ["Oporto", "Faro"],
    "berlin": ["Hamburgo", "Múnich"],
    "barcelona": ["Girona", "Valencia"],
    "madrid": ["Valencia", "Zaragoza"],
    "malaga": ["Sevilla", "Granada"],
    "sevilla": ["Málaga", "Jerez"],
    "amsterdam": ["Bruselas", "Róterdam"],
    "milan": ["Venecia", "Turín"],
    "oporto": ["Lisboa", "Vigo"],
}
_SIN_TILDES = str.maketrans("áéíóúüñ", "aeiouun")


def numero(*partes) -> int:
    """Convierte los datos de entrada en un número fijo (mismo texto -> mismo número)."""
    return int(hashlib.md5("|".join(map(str, partes)).lower().encode()).hexdigest(), 16)


def clave_ciudad(ciudad: str) -> str:
    """Normaliza el nombre de una ciudad (minúsculas, sin tildes) para usarlo como clave."""
    return ciudad.strip().lower().translate(_SIN_TILDES)


def vuelos_del_dia(origen: str, destino: str, dia: date) -> list[dict]:
    """Los vuelos que existen ese día en esa ruta. No depende de la agencia."""
    vuelos = []
    for k in range(VUELOS_POR_DIA):
        semilla = ("mercado", clave_ciudad(origen), clave_ciudad(destino), dia, k)
        aerolinea = AEROLINEAS[numero(*semilla, "aerolinea") % len(AEROLINEAS)]
        escalas = 1 if numero(*semilla, "escalas") % 6 == 0 else 0
        salida = datetime.combine(dia, time.fromisoformat(HORAS[numero(*semilla, "hora") % len(HORAS)]))
        duracion = timedelta(minutes=120 + numero(*semilla, "duracion") % 50 + 110 * escalas)
        vuelos.append(
            {
                "aerolinea": aerolinea,
                "origen": origen,
                "destino": destino,
                "salida": salida,
                "llegada": salida + duracion,
                "escalas": escalas,
            }
        )
    return vuelos


def precio_base(origen: str, destino: str) -> float:
    """Precio de referencia por persona (ida y vuelta) de una ruta, igual en todas las agencias."""
    return 90 + numero("ruta", clave_ciudad(origen), clave_ciudad(destino)) % 140


class Mercado:
    """El mercado tal como lo ve una agencia: mismos vuelos, con su factor de precio, sus tarifas y su prefijo."""

    def __init__(
        self, agencia: str, prefijo_id: str, factor_agencia: float, tarifas: list[dict], num_ofertas: int = 10
    ):
        """Datos propios de la agencia: nombre interno, prefijo de los ids, factor de precio y tarifas."""
        self.agencia, self.prefijo_id = agencia, prefijo_id
        self.factor_agencia, self.tarifas, self.num_ofertas = factor_agencia, tarifas, num_ofertas

    def _num_alternativas(self, origen, destino, fecha_ida, fecha_vuelta) -> int:
        """Decide cuántas de las 10 ofertas de esta búsqueda serán alternativas (2 o 3)."""
        return 2 + numero(self.agencia, clave_ciudad(origen), clave_ciudad(destino), fecha_ida, fecha_vuelta, "alt") % 2

    def plan(self, origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int, i: int) -> dict:
        """Decide la oferta número i de una búsqueda, en un formato neutro que cada agencia convierte al suyo.

        Las primeras ofertas son exactamente lo buscado; las 2 o 3 últimas son alternativas
        con otras fechas (uno o dos días antes o después) o con un destino cercano.
        """
        busqueda = (self.agencia, clave_ciudad(origen), clave_ciudad(destino), fecha_ida, fecha_vuelta)
        n_alt = self._num_alternativas(origen, destino, fecha_ida, fecha_vuelta)
        if i >= self.num_ofertas - n_alt:
            cercanas = CERCANAS.get(clave_ciudad(destino))
            if cercanas and numero(*busqueda, i, "tipo_alt") % 2 == 0:
                destino = cercanas[numero(*busqueda, i, "cercana") % len(cercanas)]
            else:
                dias = timedelta(days=[-2, -1, 1, 2][numero(*busqueda, i, "dias") % 4])
                fecha_ida, fecha_vuelta = fecha_ida + dias, fecha_vuelta + dias

        # Combinaciones vuelo de ida x vuelo de vuelta x tarifa, ordenadas de forma fija por agencia
        ida, vuelta = vuelos_del_dia(origen, destino, fecha_ida), vuelos_del_dia(destino, origen, fecha_vuelta)
        todas = [
            (a, b, t) for a in range(VUELOS_POR_DIA) for b in range(VUELOS_POR_DIA) for t in range(len(self.tarifas))
        ]
        # Se prefiere ida y vuelta con la misma aerolínea; si hay pocas, se usan todas
        misma_aerolinea = [c for c in todas if ida[c[0]]["aerolinea"] == vuelta[c[1]]["aerolinea"]]
        combinaciones = sorted(
            misma_aerolinea if len(misma_aerolinea) >= self.num_ofertas else todas,
            key=lambda c: numero(*busqueda, "orden", *c),
        )
        a, b, tarifa = combinaciones[i % len(combinaciones)]
        vuelo_ida, vuelo_vuelta = ida[a], vuelta[b]

        factor_vuelos = (FACTOR_AEROLINEA[vuelo_ida["aerolinea"]] + FACTOR_AEROLINEA[vuelo_vuelta["aerolinea"]]) / 2
        variacion = 0.88 + numero(*busqueda, i, "precio") % 25 / 100  # entre -12 % y +12 %
        precio_persona = (
            precio_base(origen, destino)
            * factor_vuelos
            * self.factor_agencia
            * variacion
            * self.tarifas[tarifa]["factor"]
        )
        return {
            "ida": vuelo_ida,
            "vuelta": vuelo_vuelta,
            "tarifa": self.tarifas[tarifa],
            "personas": personas,
            "precio_persona_eur": round(precio_persona, 2),
        }

    def codificar_id(
        self, origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int, i: int
    ) -> str:
        """Construye el id de la oferta: prefijo de la agencia + datos de la búsqueda y posición en Base64 URL."""
        texto = f"{origen}|{destino}|{fecha_ida.isoformat()}|{fecha_vuelta.isoformat()}|{personas}|{i}"
        return self.prefijo_id + base64.urlsafe_b64encode(texto.encode("utf-8")).decode("ascii").rstrip("=")

    def decodificar_id(self, id_oferta: str) -> tuple | None:
        """Devuelve (origen, destino, fecha_ida, fecha_vuelta, personas, i) o None si el id no es válido."""
        if not id_oferta.startswith(self.prefijo_id):
            return None
        codigo = id_oferta[len(self.prefijo_id) :]
        try:
            texto = base64.urlsafe_b64decode(codigo + "=" * (-len(codigo) % 4)).decode("utf-8")
            origen, destino, ida, vuelta, personas, i = texto.split("|")
            datos = (origen, destino, date.fromisoformat(ida), date.fromisoformat(vuelta), int(personas), int(i))
        except (ValueError, UnicodeDecodeError):
            return None
        if not 0 <= datos[5] < self.num_ofertas or datos[4] < 1:
            return None
        return datos
