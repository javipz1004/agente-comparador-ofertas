"""Structured Outputs: la forma exacta de la respuesta final que devuelve el modelo."""

from typing import Literal

from pydantic import BaseModel, Field


class RespuestaModelo(BaseModel):
    """Respuesta final del modelo: tipo, texto, ofertas mencionadas y criterio de la recomendación."""

    tipo: Literal["recomendacion", "detalle", "pregunta", "fuera_de_ambito"]
    mensaje: str = Field(description="Texto para el usuario")
    refs_ofertas: list[str] = Field(
        description="Refs de las ofertas mencionadas, en el orden del texto (la recomendada primero); "
        "lista vacía si no hay"
    )
    criterio: Literal["mas_barata", "mas_barata_directa", "otro", "ninguno"] = Field(
        description="Criterio con el que se eligió la oferta recomendada; ninguno si no se recomienda nada"
    )
    motivo_criterio: str = Field(
        description="Si el criterio es otro, por qué se recomienda esa oferta; si no, cadena vacía"
    )
