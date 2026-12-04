"""Endpoints de ofertas: reciben la petición HTTP, llaman al servicio y devuelven la respuesta."""

from datetime import date

from fastapi import APIRouter, HTTPException, Query

from app.core.config import MAX_PERSONAS
from app.schemas.oferta import DetalleOferta, Oferta
from app.services import oferta_service

router = APIRouter(prefix="/ofertas", tags=["ofertas"])


@router.get("", response_model=list[Oferta])
def buscar_ofertas(
    origen: str, destino: str, fecha_ida: date, fecha_vuelta: date, personas: int = Query(ge=1, le=MAX_PERSONAS)
):
    """GET /ofertas: busca vuelos de ida y vuelta. Traduce los errores del servicio a 400."""
    try:
        return oferta_service.buscar_ofertas(origen, destino, fecha_ida, fecha_vuelta, personas)
    except oferta_service.FechasInvalidasError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/{id_oferta}", response_model=DetalleOferta)
def detalle_oferta(id_oferta: str):
    """GET /ofertas/{id}: detalle de una oferta. Traduce 'no encontrada' a 404."""
    try:
        return oferta_service.obtener_detalle(id_oferta)
    except oferta_service.OfertaNoEncontradaError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
