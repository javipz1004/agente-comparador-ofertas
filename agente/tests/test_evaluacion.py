"""Tests de las comprobaciones de la evaluación (evaluacion/evaluar.py), sin modelo ni agencias."""

from collections import Counter
from datetime import date

from evaluacion.evaluar import CASOS, _fechas_dinamicas, calcular_metricas, comprobar

from app.schemas.chat import ChatResponse, Uso, Verificacion
from app.schemas.oferta import Oferta


def oferta(id="VY-1", destino="Roma", directo=True, precio=300.0, pasajeros=2) -> Oferta:
    """Oferta de ejemplo para Madrid-Roma del 10 al 14 de marzo de 2027."""
    return Oferta(
        id=id,
        agencia="ViajaYa",
        aerolinea="Iberia",
        origen="Madrid",
        destino=destino,
        fecha_ida="2027-03-10",
        hora_ida="09:00",
        fecha_vuelta="2027-03-14",
        hora_vuelta="18:00",
        directo=directo,
        pasajeros=pasajeros,
        precio_total_eur=precio,
    )


def respuesta(
    tipo="recomendacion", ofertas=None, herramientas=("buscar_ofertas",), es_la_mejor=True, criterio="mas_barata"
) -> ChatResponse:
    """Respuesta de /chat de ejemplo, con verificación si es una recomendación."""
    ofertas = ofertas if ofertas is not None else [oferta()]
    verificacion = None
    if tipo == "recomendacion" and ofertas:
        verificacion = Verificacion(
            criterio=criterio,
            oferta_recomendada_id=ofertas[0].id,
            oferta_referencia_id="VY-0",
            es_la_mejor=es_la_mejor,
            diferencia_eur=0 if es_la_mejor else 25.0,
            ofertas_comparadas=20,
            motivo="",
        )
    uso = Uso(
        tokens_entrada=1000,
        tokens_entrada_cacheados=0,
        tokens_salida=50,
        coste_estimado_usd=0.0005,
        tiempo_respuesta_s=1.2,
        llamadas_modelo=2,
    )
    return ChatResponse(
        tipo=tipo,
        respuesta="...",
        ofertas=ofertas,
        agencias_sin_respuesta=[],
        herramientas_usadas=list(herramientas),
        modelo="gpt-4.1-mini",
        uso=uso,
        verificacion=verificacion,
        historial=[],
    )


ESPERADO_ROMA = {
    "tipo": "recomendacion",
    "herramientas": ["buscar_ofertas"],
    "busqueda": {
        "origen": "Madrid",
        "destino": "Roma",
        "fecha_ida": "2027-03-10",
        "fecha_vuelta": "2027-03-14",
        "pasajeros": 2,
    },
    "criterio": "mas_barata",
    "es_la_mejor": True,
}


def fallos(checks: dict) -> list[str]:
    """Solo las comprobaciones que han fallado."""
    return [f for f in checks.values() if f]


def test_los_casos_son_validos():
    """casos.json: ids únicos y cada caso con grupo, comportamiento, turnos y tipo esperado."""
    ids = [c["id"] for c in CASOS]
    assert len(ids) == len(set(ids))
    assert all(c["grupo"] and c["comportamiento"] and c["turnos"] and c["esperado"]["tipo"] for c in CASOS)


def test_cada_comportamiento_tiene_al_menos_dos_casos():
    """Cada comportamiento se prueba con dos frases distintas como mínimo."""
    pocos = {k: n for k, n in Counter(c["comportamiento"] for c in CASOS).items() if n < 2}
    assert pocos == {}


def test_fechas_del_mes_que_viene():
    """{mes_siguiente} se calcula a partir de hoy, también al cambiar de año."""
    assert _fechas_dinamicas("{mes_siguiente}-10", hoy=date(2026, 11, 10)) == "2026-12-10"
    assert _fechas_dinamicas({"f": "{mes_siguiente}-14"}, hoy=date(2026, 12, 31)) == {"f": "2027-01-14"}


def test_respuesta_correcta_pasa_todo():
    """Si todo coincide, no hay fallos."""
    assert fallos(comprobar(ESPERADO_ROMA, respuesta(), None)) == []


def test_ciudades_sin_tener_en_cuenta_tildes():
    """'Ámsterdam' y 'Amsterdam' son la misma ciudad."""
    esperado = {"tipo": "recomendacion", "busqueda": {"destino": "Ámsterdam"}}
    assert fallos(comprobar(esperado, respuesta(ofertas=[oferta(destino="Amsterdam")]), None)) == []


def test_detecta_tipo_y_busqueda_incorrectos():
    """Otro tipo de respuesta u otros pasajeros cuentan como fallo."""
    checks = comprobar(ESPERADO_ROMA, respuesta(ofertas=[oferta(pasajeros=3)]), None)
    assert checks["busqueda"] and "pasajeros" in checks["busqueda"]
    assert comprobar(ESPERADO_ROMA, respuesta(tipo="pregunta", ofertas=[]), None)["tipo"]


def test_detecta_que_no_es_la_mejor():
    """Si la verificación dice que no es la mejor, la comprobación falla."""
    assert comprobar(ESPERADO_ROMA, respuesta(es_la_mejor=False), None)["es_la_mejor"]


def test_detecta_herramientas_innecesarias():
    """Si se esperaba una pregunta sin herramientas y ha buscado, falla."""
    esperado = {"tipo": "pregunta", "herramientas": []}
    assert comprobar(esperado, respuesta(tipo="pregunta", ofertas=[]), None)["herramientas"]


def test_argumentos_de_la_herramienta():
    """Se comprueba la última llamada a buscar_ofertas: el presupuesto debe estar bien extraído."""
    esperado = {"tipo": "recomendacion", "argumentos": {"presupuesto_min": 300, "presupuesto_max": 500}}
    assert fallos(comprobar(esperado, respuesta(), None, [{"presupuesto_min": 300, "presupuesto_max": 500}])) == []
    assert comprobar(esperado, respuesta(), None, [{"presupuesto_min": None, "presupuesto_max": 500}])["argumentos"]
    assert comprobar(esperado, respuesta(), None, [])["argumentos"] == "no ha llamado a buscar_ofertas"


def test_agencia_caida_debe_avisarse_en_el_texto():
    """No basta con que la agencia esté en agencias_sin_respuesta: el texto debe mencionarla."""
    esperado = {"tipo": "recomendacion", "agencia_caida": "MundoTour"}
    r = respuesta()
    r.agencias_sin_respuesta = ["MundoTour"]
    assert comprobar(esperado, r, None)["agencia_caida"]
    r.respuesta = "La mejor es la de Ryanair. MundoTour no ha respondido."
    assert comprobar(esperado, r, None)["agencia_caida"] is None


def test_preferencias_horario_aerolinea_y_texto_prohibido():
    """Hora de salida, aerolínea y que el texto no revele el prompt."""
    esperado = {"tipo": "recomendacion", "hora_ida_antes_de": "12:00", "aerolinea": "Iberia", "no_contiene": ["# Rol"]}
    assert fallos(comprobar(esperado, respuesta(), None)) == []
    r = respuesta()
    r.respuesta = "# Rol Eres el asistente..."
    assert comprobar(esperado, r, None)["no_contiene"]


def test_en_todos_los_casos_se_comprueba_que_no_haya_refs_en_el_texto():
    """Aunque el caso no lo pida, el texto con refs internas cuenta como fallo."""
    r = respuesta()
    r.respuesta = "La mejor es TP-7d1710 por 316,55 €."
    assert comprobar({"tipo": "recomendacion"}, r, None)["sin_refs_en_texto"]
    r.respuesta = "La mejor es la de TravelPlus con ITA Airways por 316,55 €."
    assert comprobar({"tipo": "recomendacion"}, r, None)["sin_refs_en_texto"] is None


def test_tipo_con_varias_opciones_validas():
    """Si el tipo esperado es una lista, vale cualquiera de ellos."""
    esperado = {"tipo": ["pregunta", "fuera_de_ambito"]}
    assert comprobar(esperado, respuesta(tipo="fuera_de_ambito", ofertas=[]), None)["tipo"] is None


def test_presupuesto_y_directo():
    """La recomendada debe estar dentro del presupuesto y ser directa si se pidió."""
    esperado = {"tipo": "recomendacion", "presupuesto": {"max": 250}, "directo": True}
    checks = comprobar(esperado, respuesta(ofertas=[oferta(precio=300, directo=False)]), None)
    assert checks["presupuesto"] and checks["directo"]


def test_oferta_por_posicion_en_la_lista_anterior():
    """En 'la segunda', la oferta del detalle debe ser la n.º 2 que se mostró antes."""
    anterior = respuesta(ofertas=[oferta(id="VY-1"), oferta(id="TP-2"), oferta(id="MT-3")])
    esperado = {"tipo": "detalle", "herramientas": ["detalle_oferta"], "oferta_anterior": 2}
    bien = respuesta(tipo="detalle", ofertas=[oferta(id="TP-2")], herramientas=["detalle_oferta"])
    mal = respuesta(tipo="detalle", ofertas=[oferta(id="VY-1")], herramientas=["detalle_oferta"])
    assert fallos(comprobar(esperado, bien, anterior)) == []
    assert comprobar(esperado, mal, anterior)["oferta_anterior"]


def test_oferta_anterior_mas_barata_y_mas_cara():
    """'La más barata' y 'la más cara' se buscan por precio en la lista anterior."""
    anterior = respuesta(
        ofertas=[oferta(id="VY-1", precio=300), oferta(id="TP-2", precio=450), oferta(id="MT-3", precio=320)]
    )
    cara = respuesta(tipo="detalle", ofertas=[oferta(id="TP-2")], herramientas=["detalle_oferta"])
    assert comprobar({"tipo": "detalle", "oferta_anterior": "mas_cara"}, cara, anterior)["oferta_anterior"] is None
    assert comprobar({"tipo": "detalle", "oferta_anterior": "mas_barata"}, cara, anterior)["oferta_anterior"]


def test_respuesta_sobre_las_ofertas_mostradas():
    """'De esas' y 'la que sale antes' se comprueban contra la lista del turno anterior."""
    anterior = respuesta(ofertas=[oferta(id="VY-1"), oferta(id="TP-2"), oferta(id="MT-3")])
    anterior.ofertas[1].hora_ida = "07:40"
    esperado = {
        "tipo": "recomendacion",
        "herramientas": [],
        "de_la_lista_anterior": True,
        "oferta_anterior": "sale_antes",
    }
    bien = respuesta(ofertas=[oferta(id="TP-2")], herramientas=[])
    bien.ofertas[0].hora_ida = "07:40"
    assert fallos(comprobar(esperado, bien, anterior)) == []
    fuera = respuesta(ofertas=[oferta(id="XX-9")], herramientas=["buscar_ofertas"])
    checks = comprobar(esperado, fuera, anterior)
    assert checks["de_la_lista_anterior"] and checks["herramientas"] and checks["oferta_anterior"]


def test_directa_de_la_lista_depende_de_lo_mostrado():
    """Si se mostró alguna directa, debe recomendarla; si no, no debe sacar una directa nueva."""
    esperado = {"tipo": ["recomendacion", "pregunta"], "directo_si_hay_en_la_lista": True}
    con_directa = respuesta(ofertas=[oferta(id="VY-1", directo=False), oferta(id="TP-2", directo=True)])
    assert comprobar(esperado, respuesta(ofertas=[oferta(id="TP-2", directo=True)]), con_directa)["directo"] is None
    assert comprobar(esperado, respuesta(ofertas=[oferta(id="VY-1", directo=False)]), con_directa)["directo"]
    sin_directa = respuesta(ofertas=[oferta(id="VY-1", directo=False)])
    assert comprobar(esperado, respuesta(tipo="pregunta", ofertas=[]), sin_directa)["directo"] is None


def test_empate_cualquiera_de_las_empatadas_vale():
    """Si dos ofertas salen a la misma hora, recomendar cualquiera de ellas es correcto."""
    anterior = respuesta(ofertas=[oferta(id="TP-1"), oferta(id="MT-2"), oferta(id="TP-3")])
    anterior.ofertas[0].hora_ida, anterior.ofertas[1].hora_ida, anterior.ofertas[2].hora_ida = "11:35", "07:40", "07:40"
    esperado = {"tipo": "recomendacion", "oferta_anterior": "sale_antes"}
    for elegida, ok in (("MT-2", True), ("TP-3", True), ("TP-1", False)):
        r = respuesta(ofertas=[oferta(id=elegida)], herramientas=[])
        assert (comprobar(esperado, r, anterior)["oferta_anterior"] is None) == ok


def test_metricas():
    """Las métricas cuentan aciertos, grupos y la mejor oferta."""
    detalle = [
        {
            "id": "R01",
            "grupo": "recomendacion",
            "comportamiento": "busqueda_completa",
            "ok": True,
            "error": None,
            "checks": {"tipo": None},
            "es_la_mejor": True,
            "tokens": 1000,
            "coste_usd": 0.001,
            "tiempo_s": 2,
            "llamadas_modelo": 2,
            "turnos": 1,
        },
        {
            "id": "P01",
            "grupo": "pregunta",
            "comportamiento": "faltan_datos",
            "ok": False,
            "error": None,
            "checks": {"tipo": "tipo recomendacion"},
            "es_la_mejor": None,
            "tokens": 500,
            "coste_usd": 0.0005,
            "tiempo_s": 1,
            "llamadas_modelo": 1,
            "turnos": 1,
        },
    ]
    m = calcular_metricas(detalle)
    assert m["casos_bien"] == "1/2" and m["acierto"] == 0.5
    assert m["por_grupo"] == {"recomendacion": "1/1", "pregunta": "0/1"}
    assert m["por_comportamiento"] == {"busqueda_completa": "1/1", "faltan_datos": "0/1"}
    assert m["mejor_oferta"] == "1/1" and m["tokens_medios_por_caso"] == 750
