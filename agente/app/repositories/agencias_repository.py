"""Clientes HTTP de las tres agencias. Devuelven sus respuestas tal cual, sin normalizar.

Si una agencia no responde (timeout, conexión rechazada o 502/503/504), se reintenta una vez
(REINTENTOS_AGENCIAS). Motivo: en Azure Container Apps las agencias escalan a cero y la primera
petición tras un rato sin uso puede tardar más que el timeout mientras arranca el contenedor;
el reintento llega con la agencia ya despierta.
"""

import logging

import httpx

from app.core import config

log = logging.getLogger(__name__)

# Errores pasajeros que merecen un reintento. Un 400 o un 404 no se reintentan: son respuestas válidas.
_ESTADOS_PASAJEROS = {502, 503, 504}

# Solo para los tests: permite sustituir la red por respuestas simuladas (httpx.MockTransport)
_transporte: httpx.AsyncBaseTransport | None = None


async def _get(agencia: str, ruta: str, params: dict | None = None) -> httpx.Response:
    """GET a una agencia, con reintentos si no responde. Si se agotan, lanza el último error."""
    ajustes = config.get_settings()
    intentos = 1 + ajustes.reintentos_agencias
    async with httpx.AsyncClient(
        base_url=ajustes.agencias[agencia], timeout=ajustes.timeout_agencias_s, transport=_transporte
    ) as cliente:
        for intento in range(1, intentos + 1):
            try:
                r = await cliente.get(ruta, params=params)
                if r.status_code not in _ESTADOS_PASAJEROS or intento == intentos:
                    return r
                motivo = f"HTTP {r.status_code}"
            except (httpx.TimeoutException, httpx.ConnectError) as e:
                if intento == intentos:
                    raise
                motivo = repr(e)
            log.info("Agencia %s sin respuesta (%s); reintento %d de %d", agencia, motivo, intento, intentos - 1)
    raise AssertionError("inalcanzable")  # el bucle siempre devuelve o lanza


async def buscar(agencia: str, params: dict) -> list[dict]:
    """Llama a GET /ofertas de una agencia y devuelve su respuesta tal cual (sin normalizar)."""
    r = await _get(agencia, "/ofertas", params)
    r.raise_for_status()
    return r.json()


async def detalle(agencia: str, id_oferta: str) -> dict | None:
    """Devuelve el detalle de la oferta, o None si la agencia responde 404."""
    r = await _get(agencia, f"/ofertas/{id_oferta}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()
