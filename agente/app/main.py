"""Punto de entrada de la API de AgenteComparadorDeOfertas."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core import config, telemetria
from app.routers import chat, health

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

# Antes de crear la app: así se instrumentan FastAPI y httpx (solo si hay connection string)
telemetria.configurar()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Al arrancar, lee y valida la configuración: si falta una variable obligatoria, el agente no arranca."""
    config.get_settings()
    yield


app = FastAPI(title="AgenteComparadorDeOfertas", lifespan=lifespan)
app.include_router(health.router)
app.include_router(chat.router)
