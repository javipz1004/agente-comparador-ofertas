"""Métricas propias del agente: se comprueba que registrar_respuesta envía los valores correctos."""

import pytest
from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from app.core import telemetria

_lector = InMemoryMetricReader()


@pytest.fixture(scope="module", autouse=True)
def proveedor_en_memoria():
    """Instala un proveedor de métricas que las guarda en memoria (en Azure, las envía a Application Insights)."""
    metrics.set_meter_provider(MeterProvider(metric_readers=[_lector]))


def _valores() -> dict:
    """Nombre de la métrica -> lista de (atributos, valor) de sus puntos."""
    datos = _lector.get_metrics_data()
    resultado = {}
    for rm in datos.resource_metrics if datos else []:
        for sm in rm.scope_metrics:
            for m in sm.metrics:
                # Contadores: value; histogramas: sum (con un solo valor, es ese valor)
                resultado[m.name] = [
                    (dict(p.attributes), getattr(p, "value", None) or getattr(p, "sum", None))
                    for p in m.data.data_points
                ]
    return resultado


def test_sin_connection_string_no_se_configura(monkeypatch):
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    assert telemetria.configurar() is False


def test_registra_las_metricas_de_una_respuesta():
    telemetria.registrar_respuesta(
        tipo="recomendacion",
        modelo="gpt-5-mini",
        tokens_entrada=6000,
        tokens_salida=500,
        coste_usd=0.0025,
        tiempo_s=9.1,
        llamadas_modelo=2,
        agencias_sin_respuesta=["MundoTour"],
        es_la_mejor=True,
    )
    v = _valores()
    assert ({"tipo": "recomendacion", "modelo": "gpt-5-mini"}, 1) in v["agente.peticiones"]
    tokens = {a["direccion"]: valor for a, valor in v["agente.tokens"]}
    assert tokens == {"entrada": 6000, "salida": 500}
    assert v["agente.coste_usd"][0][1] == pytest.approx(0.0025)
    assert v["agente.tiempo_respuesta"][0][1] == pytest.approx(9.1)
    assert ({"agencia": "MundoTour"}, 1) in v["agente.agencias_sin_respuesta"]
    assert ({"es_la_mejor": "true"}, 1) in v["agente.recomendaciones"]
