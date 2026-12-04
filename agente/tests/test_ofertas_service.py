import asyncio
from datetime import date

import pytest

from app.services import ofertas_service

BUSQUEDA = dict(
    origen="Madrid", destino="Roma", fecha_ida=date(2027, 3, 10), fecha_vuelta=date(2027, 3, 14), personas=2
)


def buscar(**extra):
    """Lanza la búsqueda de referencia con los cambios indicados."""
    return asyncio.run(ofertas_service.buscar_ofertas(**{**BUSQUEDA, **extra}))


def exactas_en_datos(*agencias):
    """Cuántas ofertas de los datos de prueba son exactamente Madrid-Roma del 10 al 14 de marzo."""
    from app.services.normalizacion import normalizar
    from tests.conftest import ARCHIVO, cargar

    return sum(
        1
        for a in agencias
        for o in cargar(f"{ARCHIVO[a]}_busqueda")
        if normalizar(a, o).destino == "Roma"
        and str(normalizar(a, o).fecha_ida) == "2027-03-10"
        and str(normalizar(a, o).fecha_vuelta) == "2027-03-14"
    )


def test_junta_las_tres_agencias_y_ordena_por_precio(agencias_simuladas):
    """Junta las ofertas exactas de las tres agencias, ordenadas de más barata a más cara."""
    r = buscar()
    precios = [o.precio_total_eur for o in r["ofertas"]]
    assert precios == sorted(precios)
    assert r["total_en_presupuesto"] == exactas_en_datos("ViajaYa", "TravelPlus", "MundoTour")
    assert len(r["ofertas"]) == 10  # al modelo solo le llegan las 10 más baratas
    assert {o.agencia for o in r["ofertas"]} <= {"ViajaYa", "TravelPlus", "MundoTour"}


def test_filtro_por_rango_de_presupuesto(agencias_simuladas):
    """Solo devuelve ofertas dentro del presupuesto mínimo y máximo."""
    r = buscar(presupuesto_min=300, presupuesto_max=500)
    assert r["ofertas"]
    assert all(300 <= o.precio_total_eur <= 500 for o in r["ofertas"])


def test_sin_ofertas_en_presupuesto_propone_las_mas_cercanas(agencias_simuladas):
    """Si nada cumple el presupuesto, propone las 3 más cercanas."""
    r = buscar(presupuesto_max=50)
    assert r["ofertas"] == [] and r["total_en_presupuesto"] == 0
    cercanas = r["ofertas_mas_cercanas_fuera_de_presupuesto"]
    assert len(cercanas) == 3
    assert cercanas[0].precio_total_eur == min(o.precio_total_eur for o in buscar()["ofertas"])


def test_si_una_agencia_falla_sigue_con_las_demas(agencias_simuladas):
    """Si una agencia falla, sigue con las otras y la indica en agencias_sin_respuesta."""
    agencias_simuladas.add("TravelPlus")
    r = buscar()
    assert r["agencias_sin_respuesta"] == ["TravelPlus"]
    assert r["total_en_presupuesto"] == exactas_en_datos("ViajaYa", "MundoTour")
    assert all(o.agencia != "TravelPlus" for o in r["ofertas"])


def test_alternativas_van_aparte_y_marcadas(agencias_simuladas):
    """Las alternativas (otras fechas o destinos) van en su propia lista y marcadas."""
    r = buscar()
    assert all(o.coincide_con_busqueda for o in r["ofertas"])
    alternativas = r["alternativas_otras_fechas_o_destinos"]
    assert 1 <= len(alternativas) <= 3
    for o in alternativas:
        assert not o.coincide_con_busqueda
        assert o.destino != "Roma" or o.fecha_ida != date(2027, 3, 10)


def test_fecha_pasada():
    """Una fecha de ida pasada se rechaza."""
    with pytest.raises(ofertas_service.DatosBusquedaInvalidosError):
        buscar(fecha_ida=date(2023, 6, 2), fecha_vuelta=date(2023, 6, 5))


def test_fechas_incoherentes():
    """Una vuelta anterior a la ida se rechaza."""
    with pytest.raises(ofertas_service.DatosBusquedaInvalidosError):
        buscar(fecha_ida=date(2027, 3, 14), fecha_vuelta=date(2027, 3, 10))


def test_detalle_va_a_la_agencia_del_prefijo(agencias_simuladas):
    """El detalle se pide a la agencia que indica el prefijo del id."""
    from tests.conftest import cargar

    id_mt = cargar("mundotour_detalle")["codigo"]
    o = asyncio.run(ofertas_service.detalle_oferta(id_mt))
    assert o.agencia == "MundoTour" and o.equipaje


def test_detalle_de_id_desconocido():
    """Un id sin prefijo conocido da OfertaNoEncontradaError."""
    with pytest.raises(ofertas_service.OfertaNoEncontradaError):
        asyncio.run(ofertas_service.detalle_oferta("XX-123"))


def test_detalle_con_agencia_caida(agencias_simuladas):
    """Si la agencia del id no responde, da AgenciaNoDisponibleError."""
    from tests.conftest import cargar

    agencias_simuladas.add("ViajaYa")
    with pytest.raises(ofertas_service.AgenciaNoDisponibleError):
        asyncio.run(ofertas_service.detalle_oferta(cargar("viajaya_detalle")["id"]))
