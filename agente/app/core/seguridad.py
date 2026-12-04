"""Protección de POST /chat con una API key en la cabecera X-API-Key."""

import logging
import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from app.core import config

log = logging.getLogger("agente")
cabecera_api_key = APIKeyHeader(name="X-API-Key", auto_error=False, description="Clave de acceso al agente")


def comprobar_api_key(clave: str | None = Security(cabecera_api_key)) -> None:
    # Si la clave no está configurada, se rechaza todo: mejor cerrado que abierto por error
    """Dependencia de FastAPI: deja pasar la petición solo si la cabecera X-API-Key es la configurada."""
    api_key_agente = config.get_settings().api_key_agente
    if not api_key_agente:
        log.error("API_KEY_AGENTE no está configurada: se rechazan todas las peticiones a /chat")
        raise HTTPException(status_code=401, detail="API key no válida")
    # compare_digest compara en tiempo constante, para no dar pistas por lo que tarda
    if not clave or not secrets.compare_digest(clave, api_key_agente):
        raise HTTPException(status_code=401, detail="API key no válida")
