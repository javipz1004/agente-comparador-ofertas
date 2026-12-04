"""Datos y dobles de prueba comunes.

Las respuestas de las agencias son reales (capturadas de las tres APIs para Madrid-Roma,
10-14/03/2027, 2 personas) y están en tests/datos. Así los tests no necesitan red.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core import config
from app.repositories import agencias_repository, modelo_repository
from app.schemas.respuesta_modelo import RespuestaModelo

API_KEY_TEST = "clave-de-prueba"


def ajustes_de_prueba(**cambios) -> config.Settings:
    """Configuración para los tests: valores ficticios, sin leer el .env del portátil."""
    valores = {
        "openai_endpoint": "https://falso.openai.azure.com/openai/v1/",
        "openai_api_key": "clave-falsa",
        "api_key_agente": API_KEY_TEST,
        **cambios,
    }
    return config.Settings(_env_file=None, **valores)


@pytest.fixture(autouse=True)
def ajustes(monkeypatch):
    """En todos los tests se usa la configuración de prueba. Devuelve una función para cambiar valores."""
    actual = {"ajustes": ajustes_de_prueba()}
    monkeypatch.setattr(config, "get_settings", lambda: actual["ajustes"])

    def cambiar(**cambios):
        """Sustituye la configuración de prueba por otra con los valores indicados."""
        actual["ajustes"] = ajustes_de_prueba(**cambios)

    return cambiar


DATOS = Path(__file__).parent / "datos"
ARCHIVO = {"ViajaYa": "viajaya", "TravelPlus": "travelplus", "MundoTour": "mundotour"}


def cargar(nombre: str):
    """Lee un archivo JSON de tests/datos."""
    return json.loads((DATOS / f"{nombre}.json").read_text(encoding="utf-8"))


@pytest.fixture
def agencias_simuladas(monkeypatch):
    """Sustituye las llamadas HTTP a las agencias. Devuelve el conjunto de agencias 'caídas'."""
    caidas: set[str] = set()

    async def buscar(agencia, params):
        """Sustituye a la agencia real: devuelve su búsqueda guardada o falla si está 'caída'."""
        if agencia in caidas:
            raise TimeoutError(f"{agencia} no responde")
        return cargar(f"{ARCHIVO[agencia]}_busqueda")

    async def detalle(agencia, id_oferta):
        """Sustituye a la agencia real: devuelve el detalle guardado o None si el id no coincide."""
        if agencia in caidas:
            raise TimeoutError(f"{agencia} no responde")
        datos = cargar(f"{ARCHIVO[agencia]}_detalle")
        clave = next(k for k in ("id", "offer_id", "codigo") if k in datos)
        return datos if datos[clave] == id_oferta else None

    monkeypatch.setattr(agencias_repository, "buscar", buscar)
    monkeypatch.setattr(agencias_repository, "detalle", detalle)
    return caidas


def respuesta_modelo(output=None, parsed=None, entrada=1000, salida=50):
    """Imita la respuesta de la Responses API."""
    return SimpleNamespace(
        output=output or [SimpleNamespace(type="message")],
        output_parsed=parsed,
        usage=SimpleNamespace(
            input_tokens=entrada, output_tokens=salida, input_tokens_details=SimpleNamespace(cached_tokens=0)
        ),
    )


def llamada_tool(nombre: str, argumentos: dict, call_id: str = "call_1"):
    """Imita un function_call del modelo con su nombre y argumentos."""
    return SimpleNamespace(type="function_call", name=nombre, arguments=json.dumps(argumentos), call_id=call_id)


def final(
    tipo: str,
    mensaje: str = "...",
    refs_ofertas: list[str] | None = None,
    criterio: str | None = None,
    motivo_criterio: str = "",
) -> RespuestaModelo:
    """Respuesta final del modelo; por defecto, criterio mas_barata si recomienda y ninguno si no."""
    if criterio is None:
        criterio = "mas_barata" if tipo == "recomendacion" else "ninguno"
    return RespuestaModelo(
        tipo=tipo, mensaje=mensaje, refs_ofertas=refs_ofertas or [], criterio=criterio, motivo_criterio=motivo_criterio
    )


@pytest.fixture
def modelo(monkeypatch):
    """Modelo con un guion: devuelve las respuestas de la lista, una por llamada, y guarda lo que recibe."""
    estado = {"guion": [], "entradas": []}

    async def llamar(instructions, entrada, tools, formato):
        """Sustituye al modelo: devuelve la siguiente respuesta del guion y guarda lo recibido."""
        estado["entradas"].append(list(entrada))
        siguiente = estado["guion"].pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente(estado) if callable(siguiente) else siguiente

    monkeypatch.setattr(modelo_repository, "llamar", llamar)
    return estado
