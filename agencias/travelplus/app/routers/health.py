from fastapi import APIRouter

from app.core.config import NOMBRE_AGENCIA

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    """GET /health: indica que el servicio está vivo (lo usa Container Apps)."""
    return {"status": "ok", "agencia": NOMBRE_AGENCIA}
