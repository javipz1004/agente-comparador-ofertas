"""Entrada y salida de POST /chat."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.oferta import Oferta


class Mensaje(BaseModel):
    """Un mensaje del historial de la conversación."""

    rol: Literal["usuario", "asistente"]
    contenido: str
    # En los mensajes del asistente, las ofertas que se mostraron (tal como las devolvió /chat).
    # Permite entender seguimientos como "¿la segunda incluye maleta?".
    ofertas: list[Oferta] = []


class ChatRequest(BaseModel):
    """Cuerpo de POST /chat: el mensaje nuevo y el historial de la conversación."""

    mensaje: str = Field(min_length=1, max_length=2000)
    historial: list[Mensaje] = []


class Uso(BaseModel):
    """Métricas de la petición: tokens, coste estimado, tiempo y llamadas al modelo."""

    tokens_entrada: int
    tokens_entrada_cacheados: int
    tokens_salida: int
    coste_estimado_usd: float
    tiempo_respuesta_s: float
    llamadas_modelo: int


class Verificacion(BaseModel):
    """Comprobación, hecha por el código y no por el modelo, de si la oferta recomendada es la mejor."""

    criterio: Literal["mas_barata", "mas_barata_directa", "otro"]
    oferta_recomendada_id: str
    oferta_referencia_id: str | None  # la mejor según el criterio, calculada en Python
    es_la_mejor: bool | None  # None si el criterio es "otro" y no se puede comprobar
    diferencia_eur: float | None  # precio recomendada - precio referencia
    ofertas_comparadas: int  # ofertas exactas dentro del presupuesto
    motivo: str


class ChatResponse(BaseModel):
    """Respuesta de POST /chat."""

    tipo: Literal["recomendacion", "detalle", "pregunta", "fuera_de_ambito"]
    respuesta: str
    ofertas: list[Oferta]
    agencias_sin_respuesta: list[str]
    herramientas_usadas: list[str]
    modelo: str
    uso: Uso
    verificacion: Verificacion | None = None
    # Conversación actualizada: para seguir hablando, se copia tal cual como "historial" de la siguiente petición
    historial: list[Mensaje]
