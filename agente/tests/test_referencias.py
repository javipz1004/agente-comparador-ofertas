"""Tests de las referencias cortas: el modelo nunca ve los ids largos de las agencias."""

import json

from app.services.referencias import a_id, referencia, refs_en_texto, tabla
from tests.conftest import cargar, final, llamada_tool, respuesta_modelo
from tests.test_chat import ARGS_BUSQUEDA, client

# Dos ids reales de la misma búsqueda: solo cambian el prefijo y el último carácter
ID_A = "TP-TWFkcmlkfExpc2JvYXwyMDI3LTA1LTEwfDIwMjctMDUtMTV8Mnww"
ID_B = "VY-TWFkcmlkfExpc2JvYXwyMDI3LTA1LTEwfDIwMjctMDUtMTV8Mnwz"


def test_referencia_corta_estable_y_con_la_agencia():
    """La referencia es corta, siempre la misma para el mismo id y conserva el prefijo de la agencia."""
    assert referencia(ID_A) == referencia(ID_A)
    assert referencia(ID_A).startswith("TP-") and len(referencia(ID_A)) == 9


def test_ids_casi_iguales_dan_referencias_muy_distintas():
    """Ids que solo cambian en un carácter dan referencias completamente distintas."""
    ra, rb = referencia(ID_A)[3:], referencia(ID_B)[3:]
    assert sum(x == y for x, y in zip(ra, rb, strict=True)) <= 2


def test_traduccion_de_referencia_a_id():
    """La ref se traduce al id; si el modelo escribe el id completo, se acepta tal cual."""
    refs = tabla([ID_A, ID_B])
    assert a_id(referencia(ID_B), refs) == ID_B
    assert a_id(ID_A, refs) == ID_A


def test_el_modelo_no_ve_ids_largos(agencias_simuladas, modelo):
    """La salida de buscar_ofertas que recibe el modelo lleva refs, no ids."""
    modelo["guion"] = [
        respuesta_modelo(output=[llamada_tool("buscar_ofertas", ARGS_BUSQUEDA)]),
        respuesta_modelo(parsed=final(tipo="pregunta", mensaje="¿Algo más?")),
    ]
    client.post("/chat", json={"mensaje": "Madrid a Roma del 10 al 14 de marzo, 2 personas"})
    salida = next(i for i in modelo["entradas"][-1] if isinstance(i, dict) and i.get("type") == "function_call_output")
    ofertas = json.loads(salida["output"])["ofertas"]
    assert ofertas and all("id" not in o and len(o["ref"]) == 9 for o in ofertas)


def test_la_respuesta_devuelve_los_ids_reales(agencias_simuladas, modelo):
    """El modelo responde con refs; el cliente recibe las ofertas con su id real, en el mismo orden."""

    def recomendar(estado):
        """El modelo recomienda la tercera y luego la primera, usando sus refs."""
        salida = next(
            i for i in estado["entradas"][-1] if isinstance(i, dict) and i.get("type") == "function_call_output"
        )
        refs = [o["ref"] for o in json.loads(salida["output"])["ofertas"]]
        return respuesta_modelo(parsed=final(tipo="recomendacion", refs_ofertas=[refs[2], refs[0]]))

    modelo["guion"] = [respuesta_modelo(output=[llamada_tool("buscar_ofertas", ARGS_BUSQUEDA)]), recomendar]
    datos = client.post("/chat", json={"mensaje": "Madrid a Roma del 10 al 14 de marzo, 2 personas"}).json()
    assert len(datos["ofertas"]) == 2
    assert all(o["id"].startswith(("VY-", "TP-", "MT-")) and len(o["id"]) > 20 for o in datos["ofertas"])
    assert referencia(datos["ofertas"][0]["id"]) != referencia(datos["ofertas"][1]["id"])


def test_detalle_con_ref_de_una_oferta_del_historial(agencias_simuladas, modelo):
    """detalle_oferta recibe una ref de una oferta mostrada en un turno anterior y pide el id correcto."""
    detalle = cargar("viajaya_detalle")
    previa = {
        "id": detalle["id"],
        "agencia": "ViajaYa",
        "aerolinea": detalle["aerolinea"],
        "origen": "Madrid",
        "destino": "Roma",
        "fecha_ida": "2027-03-10",
        "hora_ida": "09:15",
        "fecha_vuelta": "2027-03-14",
        "hora_vuelta": "18:25",
        "directo": True,
        "pasajeros": 2,
        "precio_total_eur": detalle["precio_total_eur"],
    }
    modelo["guion"] = [
        respuesta_modelo(output=[llamada_tool("detalle_oferta", {"ref_oferta": referencia(detalle["id"])})]),
        respuesta_modelo(parsed=final(tipo="detalle", refs_ofertas=[referencia(detalle["id"])])),
    ]
    historial = [
        {"rol": "usuario", "contenido": "Madrid a Roma..."},
        {"rol": "asistente", "contenido": "Te recomiendo...", "ofertas": [previa]},
    ]
    datos = client.post("/chat", json={"mensaje": "¿La primera incluye maleta?", "historial": historial}).json()
    assert datos["tipo"] == "detalle" and datos["ofertas"][0]["id"] == detalle["id"]
    assert datos["ofertas"][0]["equipaje"] == detalle["equipaje"]


def test_detecta_refs_escritas_en_el_texto():
    """Las refs son internas: se detectan si el modelo las escribe en el texto para el usuario."""
    assert refs_en_texto("La más barata es TP-7d1710 (TravelPlus) por 316,55 €") == ["TP-7d1710"]
    assert refs_en_texto("La más barata es la de TravelPlus con ITA Airways por 316,55 €") == []
    assert refs_en_texto("Vuelo IB-3456 de Iberia") == []  # no confunde otros códigos
