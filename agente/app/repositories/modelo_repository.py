"""Cliente de Azure OpenAI (Responses API). Es el único sitio que habla con el modelo."""

from openai import AsyncOpenAI

from app.core import config

_cliente: AsyncOpenAI | None = None


def _get_cliente() -> AsyncOpenAI:
    """Crea el cliente de Azure OpenAI la primera vez y lo reutiliza en las siguientes llamadas."""
    global _cliente
    if _cliente is None:
        ajustes = config.get_settings()
        _cliente = AsyncOpenAI(
            base_url=ajustes.openai_endpoint,
            api_key=ajustes.openai_api_key,
            timeout=ajustes.timeout_modelo_s,
            max_retries=2,
        )
    return _cliente


async def llamar(instructions: str, entrada: list, tools: list[dict], formato: type):
    """Una llamada al modelo. Devuelve la respuesta de la Responses API (con output_parsed)."""
    cfg = config.get_settings()
    ajustes = {"reasoning": {"effort": "low"}} if cfg.modelo_razonamiento else {"temperature": 0.2}
    return await _get_cliente().responses.parse(
        model=cfg.openai_deployment,
        instructions=instructions,
        input=entrada,
        tools=tools,
        parallel_tool_calls=True,
        text_format=formato,
        **ajustes,
    )
