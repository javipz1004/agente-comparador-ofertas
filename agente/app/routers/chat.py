"""POST /chat: recibe el mensaje y el historial y devuelve la respuesta del agente.

Requiere la cabecera X-API-Key. /health no la pide, para que Container Apps pueda comprobar el servicio.
"""

from fastapi import APIRouter, Depends, HTTPException

from app.core.seguridad import comprobar_api_key
from app.schemas.chat import ChatRequest, ChatResponse
from app.services import agente_service

router = APIRouter(tags=["chat"], dependencies=[Depends(comprobar_api_key)])


@router.post("/chat", response_model=ChatResponse)
async def chat(peticion: ChatRequest):
    """POST /chat: pasa la petición al servicio del agente y traduce un fallo del modelo a 503."""
    try:
        return await agente_service.chat(peticion)
    except agente_service.ModeloNoDisponibleError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
