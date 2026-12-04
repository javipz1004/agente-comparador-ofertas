"""Reintentos de las llamadas a las agencias, con la red simulada por httpx.MockTransport."""

import asyncio

import httpx
import pytest

from app.repositories import agencias_repository


@pytest.fixture
def red(monkeypatch):
    """Sustituye la red: cada petición consume la siguiente respuesta de la lista (o la lanza si es un error)."""
    guion: list = []
    llamadas: list[str] = []

    def responder(request: httpx.Request):
        llamadas.append(request.url.path)
        siguiente = guion.pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente

    monkeypatch.setattr(agencias_repository, "_transporte", httpx.MockTransport(responder))
    return guion, llamadas


def test_reintenta_si_la_agencia_no_responde_a_tiempo(red):
    guion, llamadas = red
    guion += [httpx.ReadTimeout("arrancando"), httpx.Response(200, json=[{"id": "VY-1"}])]
    assert asyncio.run(agencias_repository.buscar("ViajaYa", {})) == [{"id": "VY-1"}]
    assert len(llamadas) == 2


def test_reintenta_si_responde_503(red):
    guion, llamadas = red
    guion += [httpx.Response(503), httpx.Response(200, json={"id": "TP-1"})]
    assert asyncio.run(agencias_repository.detalle("TravelPlus", "TP-1")) == {"id": "TP-1"}
    assert len(llamadas) == 2


def test_si_tampoco_responde_al_reintentar_lanza_el_error(red):
    guion, llamadas = red
    guion += [httpx.ConnectError("caída"), httpx.ConnectError("caída")]
    with pytest.raises(httpx.ConnectError):
        asyncio.run(agencias_repository.buscar("MundoTour", {}))
    assert len(llamadas) == 2  # un intento y un reintento, no más


def test_no_reintenta_un_404(red):
    guion, llamadas = red
    guion += [httpx.Response(404)]
    assert asyncio.run(agencias_repository.detalle("ViajaYa", "VY-no-existe")) is None
    assert len(llamadas) == 1


def test_sin_reintentos_si_se_desactivan(red, ajustes):
    ajustes(reintentos_agencias=0)
    guion, llamadas = red
    guion += [httpx.ReadTimeout("lenta")]
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(agencias_repository.buscar("ViajaYa", {}))
    assert len(llamadas) == 1
