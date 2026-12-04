"""Punto de entrada de la API de MundoTour (estructura plana, fechas dd/mm/aaaa y precio total en CÉNTIMOS)."""

from fastapi import FastAPI

from app.core.config import NOMBRE_AGENCIA
from app.routers import health, ofertas

app = FastAPI(title=f"Agencia {NOMBRE_AGENCIA}")
app.include_router(health.router)
app.include_router(ofertas.router)
