"""Herramientas que el modelo puede usar (function calling) y su ejecución.

El modelo decide qué herramienta llamar y con qué argumentos; el código la ejecuta.
"""

import json
from datetime import date

from app.schemas.oferta import Oferta
from app.services import ofertas_service
from app.services.referencias import a_id, referencia

TOOLS = [
    {
        "type": "function",
        "name": "buscar_ofertas",
        "description": "Busca vuelos de ida y vuelta en las tres agencias. Devuelve las ofertas con el precio "
        "total en euros, ordenadas de más barata a más cara y filtradas por presupuesto.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "origen": {
                    "type": "string",
                    "description": "Ciudad de salida, con su nombre completo (Madrid, no MAD)",
                },
                "destino": {
                    "type": "string",
                    "description": "Ciudad de destino, con su nombre completo (Barcelona, no BCN)",
                },
                "fecha_ida": {"type": "string", "description": "Fecha de ida, AAAA-MM-DD"},
                "fecha_vuelta": {"type": "string", "description": "Fecha de vuelta, AAAA-MM-DD"},
                "personas": {"type": "integer", "description": "Número de viajeros (1 a 9)"},
                "presupuesto_min": {"type": ["number", "null"], "description": "Precio total mínimo en euros, o null"},
                "presupuesto_max": {"type": ["number", "null"], "description": "Precio total máximo en euros, o null"},
            },
            "required": [
                "origen",
                "destino",
                "fecha_ida",
                "fecha_vuelta",
                "personas",
                "presupuesto_min",
                "presupuesto_max",
            ],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "detalle_oferta",
        "description": "Devuelve el detalle de una oferta: horarios, equipaje incluido y condiciones de cancelación.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "ref_oferta": {"type": "string", "description": "Ref de la oferta, tal como aparece en los resultados"}
            },
            "required": ["ref_oferta"],
            "additionalProperties": False,
        },
    },
]


def _a_json(obj) -> str:
    """Convierte el resultado de una herramienta a JSON para el modelo (incluidos los objetos Pydantic).

    En las ofertas, el id largo se sustituye por su referencia corta (ver referencias.py).
    """

    def convertir(o):
        """Indica a json.dumps cómo serializar los objetos Pydantic."""
        if isinstance(o, Oferta):
            datos = o.model_dump(mode="json", exclude_none=True)
            return {"ref": referencia(datos.pop("id")), **datos}
        if hasattr(o, "model_dump"):
            return o.model_dump(mode="json", exclude_none=True)
        raise TypeError(type(o))

    return json.dumps(obj, default=convertir, ensure_ascii=False)


async def ejecutar(nombre: str, argumentos: str, refs: dict[str, str] | None = None) -> tuple[dict, str]:
    """Ejecuta una herramienta. Devuelve (resultado como dict, resultado en JSON para el modelo).

    refs: referencia corta -> id de las ofertas que el modelo ha visto, para traducir la ref de detalle_oferta.

    Los errores no rompen el bucle: se devuelven al modelo como {"error": ...} para que lo explique.
    """
    try:
        args = json.loads(argumentos)
        if nombre == "buscar_ofertas":
            resultado = await ofertas_service.buscar_ofertas(
                origen=args["origen"],
                destino=args["destino"],
                fecha_ida=date.fromisoformat(args["fecha_ida"]),
                fecha_vuelta=date.fromisoformat(args["fecha_vuelta"]),
                personas=args["personas"],
                presupuesto_min=args.get("presupuesto_min"),
                presupuesto_max=args.get("presupuesto_max"),
            )
        elif nombre == "detalle_oferta":
            resultado = {"oferta": await ofertas_service.detalle_oferta(a_id(args["ref_oferta"], refs or {}))}
        else:
            resultado = {"error": f"Herramienta desconocida: {nombre}"}
    except (
        ofertas_service.DatosBusquedaInvalidosError,
        ofertas_service.OfertaNoEncontradaError,
        ofertas_service.AgenciaNoDisponibleError,
    ) as e:
        resultado = {"error": str(e)}
    except (ValueError, KeyError) as e:
        resultado = {"error": f"Argumentos no válidos: {e}"}
    para_el_modelo = {k: v for k, v in resultado.items() if not k.startswith("_")}
    return resultado, _a_json(para_el_modelo)
