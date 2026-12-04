from datetime import date

from app.core import config
from app.services.normalizacion import normalizar
from tests.conftest import cargar


def test_viajaya_ya_viene_en_euros_totales():
    """ViajaYa: el precio se mantiene y las fechas ISO se leen bien."""
    crudo = cargar("viajaya_busqueda")[0]
    o = normalizar("ViajaYa", crudo)
    assert o.precio_total_eur == crudo["precio_total_eur"]
    assert o.fecha_ida == date(2027, 3, 10) and o.fecha_vuelta == date(2027, 3, 14)
    assert o.directo == (crudo["ida"]["escalas"] == 0 and crudo["vuelta"]["escalas"] == 0)


def test_travelplus_pasa_de_dolares_por_persona_a_euros_totales():
    """TravelPlus: dólares por persona pasan a euros totales con el tipo de cambio."""
    crudo = cargar("travelplus_busqueda")[0]
    o = normalizar("TravelPlus", crudo)
    esperado = round(
        crudo["price_per_person"]["amount"] * crudo["passengers"] * config.get_settings().tipo_cambio_usd_eur, 2
    )
    assert o.precio_total_eur == esperado
    assert o.aerolinea == crudo["airline"]


def test_mundotour_pasa_de_centimos_a_euros_y_lee_fechas_ddmmaaaa():
    """MundoTour: céntimos pasan a euros y las fechas dd/mm/aaaa se leen bien."""
    crudo = cargar("mundotour_busqueda")[0]
    o = normalizar("MundoTour", crudo)
    assert o.precio_total_eur == round(crudo["importe_centimos"] / 100, 2)
    assert o.fecha_ida == date(2027, 3, 10)
    assert o.hora_ida == crudo["ida_hora"]


def test_detalle_incluye_equipaje_y_cancelacion_en_las_tres():
    """El detalle normalizado trae equipaje y cancelación en las tres agencias."""
    for agencia, archivo in [("ViajaYa", "viajaya"), ("TravelPlus", "travelplus"), ("MundoTour", "mundotour")]:
        o = normalizar(agencia, cargar(f"{archivo}_detalle"))
        assert o.equipaje and o.cancelacion
