"""Telemetría con Application Insights (OpenTelemetry).

Si existe la variable APPLICATIONINSIGHTS_CONNECTION_STRING (en Azure la pone Terraform como secreto),
se envían a Application Insights:
- las peticiones a la API (FastAPI) y las llamadas salientes con httpx (agencias y Azure OpenAI), con sus tiempos;
- los logs (incluido el registro JSON de cada /chat);
- métricas propias de cada respuesta: tokens, coste, tiempo, llamadas al modelo, agencias sin respuesta
  y si la recomendación es la mejor.
Sin esa variable (en local y en los tests) no se configura nada y las métricas no hacen nada.
"""

import logging
import os

from opentelemetry import metrics

log = logging.getLogger("agente")

# Los instrumentos se crean al importar; hasta que configurar() instala el proveedor real, no hacen nada.
_meter = metrics.get_meter("agente")
_peticiones = _meter.create_counter("agente.peticiones", description="Respuestas de /chat, por tipo")
_tokens = _meter.create_counter("agente.tokens", unit="{token}", description="Tokens de entrada y salida")
_coste = _meter.create_counter("agente.coste_usd", unit="USD", description="Coste estimado del modelo")
_tiempo = _meter.create_histogram("agente.tiempo_respuesta", unit="s", description="Tiempo de respuesta de /chat")
_llamadas = _meter.create_histogram("agente.llamadas_modelo", description="Llamadas al modelo por petición")
_sin_respuesta = _meter.create_counter("agente.agencias_sin_respuesta", description="Agencias que no responden")
_verificadas = _meter.create_counter("agente.recomendaciones", description="Recomendaciones, según si son la mejor")


def configurar() -> bool:
    """Activa Application Insights si hay connection string. Se llama antes de crear la app de FastAPI."""
    cadena = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not cadena:
        return False
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    configure_azure_monitor(connection_string=cadena)
    HTTPXClientInstrumentor().instrument()  # llamadas a las agencias y a Azure OpenAI como dependencias
    logging.getLogger("azure").setLevel(logging.WARNING)  # sin los logs internos del exportador
    log.info("Application Insights activado")
    return True


def registrar_respuesta(
    tipo: str,
    modelo: str,
    tokens_entrada: int,
    tokens_salida: int,
    coste_usd: float,
    tiempo_s: float,
    llamadas_modelo: int,
    agencias_sin_respuesta: list[str],
    es_la_mejor: bool | None,
) -> None:
    """Registra las métricas de una respuesta de /chat."""
    attrs = {"tipo": tipo, "modelo": modelo}
    _peticiones.add(1, attrs)
    _tokens.add(tokens_entrada, {**attrs, "direccion": "entrada"})
    _tokens.add(tokens_salida, {**attrs, "direccion": "salida"})
    _coste.add(coste_usd, attrs)
    _tiempo.record(tiempo_s, attrs)
    _llamadas.record(llamadas_modelo, attrs)
    for agencia in agencias_sin_respuesta:
        _sin_respuesta.add(1, {"agencia": agencia})
    if es_la_mejor is not None:
        _verificadas.add(1, {"es_la_mejor": str(es_la_mejor).lower()})
