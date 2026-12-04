"""Tests del mercado común que usan las tres agencias."""

from datetime import date

from mercado_comun import Mercado
from mercado_comun.mercado import vuelos_del_dia

TARIFAS = [{"factor": 1.0, "equipaje": "a", "cancelacion": "b"}, {"factor": 1.3, "equipaje": "c", "cancelacion": "d"}]
BUSQUEDA = ("Madrid", "Roma", date(2027, 3, 10), date(2027, 3, 14), 2)


def test_mismos_vuelos_en_todas_las_agencias():
    """Los vuelos que vende cualquier agencia salen del mismo conjunto de vuelos del día."""

    def clave(v):
        """Aerolínea, hora de salida y escalas de un vuelo."""
        return v["aerolinea"], v["salida"], v["escalas"]

    del_dia = {clave(v) for v in vuelos_del_dia("Madrid", "Roma", date(2027, 3, 10))}
    for agencia in (Mercado("a", "AA-", 1.0, TARIFAS), Mercado("b", "BB-", 0.9, TARIFAS)):
        exactas = [agencia.plan(*BUSQUEDA, i) for i in range(7)]
        assert all(clave(p["ida"]) in del_dia for p in exactas)


def test_determinista_y_precio_segun_la_agencia():
    """La misma búsqueda da el mismo plan; una agencia más cara da precios más altos."""
    barata = Mercado("a", "AA-", 0.9, TARIFAS)
    cara = Mercado("a", "BB-", 1.1, TARIFAS)
    assert barata.plan(*BUSQUEDA, 0) == barata.plan(*BUSQUEDA, 0)
    assert cara.plan(*BUSQUEDA, 0)["precio_persona_eur"] > barata.plan(*BUSQUEDA, 0)["precio_persona_eur"]


def test_id_autocontenido_ida_y_vuelta():
    """El id lleva la búsqueda y la posición, y se puede recuperar; un id de otra agencia no vale."""
    m = Mercado("a", "AA-", 1.0, TARIFAS)
    id_oferta = m.codificar_id(*BUSQUEDA, 7)
    assert id_oferta.startswith("AA-") and m.decodificar_id(id_oferta) == (*BUSQUEDA, 7)
    assert m.decodificar_id("BB-" + id_oferta[3:]) is None and m.decodificar_id("AA-basura") is None


def test_ultimas_ofertas_son_alternativas():
    """Las 2 o 3 últimas ofertas cambian de fechas o de destino."""
    m = Mercado("a", "AA-", 1.0, TARIFAS)
    alternativas = [
        p
        for p in (m.plan(*BUSQUEDA, i) for i in range(10))
        if p["ida"]["destino"] != "Roma" or p["ida"]["salida"].date() != date(2027, 3, 10)
    ]
    assert 2 <= len(alternativas) <= 3
