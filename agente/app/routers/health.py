from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    """GET /health: indica que el agente está vivo (no pide API key)."""
    return {"status": "ok", "servicio": "agente"}
