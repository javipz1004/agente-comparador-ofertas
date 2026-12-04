"""Configuración del agente con pydantic-settings, como en la formación de FastAPI.

Los valores salen de variables de entorno (en local, del archivo .env). Pydantic convierte
los tipos y valida al arrancar: si falta una variable obligatoria, el agente no arranca y
dice cuál es. La clave de Azure OpenAI y la API key nunca se escriben en el código.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

# Prefijo del id de cada oferta -> agencia que la emitió (un dato de las agencias, no configuración)
PREFIJOS_ID = {"VY-": "ViajaYa", "TP-": "TravelPlus", "MT-": "MundoTour"}


class Settings(BaseSettings):
    """Ajustes del agente. Cada campo se lee de la variable de entorno con el mismo nombre en mayúsculas."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Azure OpenAI (obligatorias: sin ellas el agente no arranca)
    openai_endpoint: str
    openai_api_key: str
    openai_deployment: str = "gpt-5-mini"  # elegido en la evaluación (ver evaluacion/LEEME.md)
    modelo_razonamiento: bool = True  # true para modelos de razonamiento (gpt-5-mini...)
    timeout_modelo_s: float = 60
    max_iteraciones: int = 5  # llamadas al modelo como máximo por petición
    max_mensajes_historial: int = 20  # mensajes recientes del historial que se envían al modelo

    # Seguridad: clave que deben enviar los clientes de POST /chat en la cabecera X-API-Key (obligatoria)
    api_key_agente: str

    # Coste estimado (dólares por millón de tokens)
    precio_entrada_usd_millon: float = 0.25
    precio_salida_usd_millon: float = 2.00

    # Agencias
    url_viajaya: str = "http://localhost:8001"
    url_travelplus: str = "http://localhost:8002"
    url_mundotour: str = "http://localhost:8003"
    timeout_agencias_s: float = 5
    reintentos_agencias: int = 1  # reintentos si una agencia no responde (arranque en frío en Azure)

    # Normalización y resultados
    tipo_cambio_usd_eur: float = 0.92
    max_ofertas_al_modelo: int = 10  # ofertas que se pasan al modelo en cada búsqueda
    max_ofertas_cercanas: int = 3  # si nada cumple el presupuesto, cuántas cercanas se proponen
    max_alternativas: int = 3  # ofertas con otras fechas o destinos que se pasan al modelo

    @property
    def agencias(self) -> dict[str, str]:
        """Nombre de cada agencia -> su URL."""
        return {"ViajaYa": self.url_viajaya, "TravelPlus": self.url_travelplus, "MundoTour": self.url_mundotour}


@lru_cache
def get_settings() -> Settings:
    """Lee la configuración una sola vez y reutiliza el mismo objeto en todas las llamadas."""
    return Settings()
