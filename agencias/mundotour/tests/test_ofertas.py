import importlib

from fastapi.testclient import TestClient

from app.main import app
from app.repositories import oferta_repository

client = TestClient(app)
ID = "codigo"  # nombre del campo id en el formato de esta agencia
BUSQUEDA = {
    "origen": "Madrid",
    "destino": "Roma",
    "fecha_ida": "2027-03-10",
    "fecha_vuelta": "2027-03-14",
    "personas": 2,
}


def _buscar():
    """Hace la búsqueda de referencia (Madrid-Roma, 10-14/03/2027, 2 personas) y devuelve el JSON."""
    return client.get("/ofertas", params=BUSQUEDA).json()


def test_health():
    """/health responde 200."""
    assert client.get("/health").status_code == 200


def test_busqueda_devuelve_diez_ofertas():
    """Una búsqueda devuelve 10 ofertas."""
    r = client.get("/ofertas", params=BUSQUEDA)
    assert r.status_code == 200
    assert len(r.json()) == 10


def test_misma_busqueda_mismo_resultado():
    """Los datos son deterministas: la misma búsqueda devuelve exactamente lo mismo."""
    assert _buscar() == _buscar()


def test_ids_unicos():
    """No se repite ningún id dentro de una búsqueda."""
    ids = [o[ID] for o in _buscar()]
    assert len(set(ids)) == len(ids)


def test_detalle_de_una_oferta():
    """El detalle de una oferta buscada responde 200."""
    id_oferta = _buscar()[0][ID]
    assert client.get(f"/ofertas/{id_oferta}").status_code == 200


def test_detalle_coincide_con_la_busqueda():
    """El detalle recalculado desde el id tiene los mismos datos que la oferta de la búsqueda."""
    for oferta in _buscar():
        detalle = client.get(f"/ofertas/{oferta[ID]}").json()
        assert {k: detalle[k] for k in oferta} == oferta


def test_detalle_tras_reinicio():
    # Simula que la API se reinicia (u otra réplica atiende la petición): el detalle
    # se recalcula a partir del id, sin depender de lo que haya en memoria.
    """El detalle funciona aunque se recargue el repositorio (como tras un reinicio u otra réplica)."""
    id_oferta = _buscar()[3][ID]
    importlib.reload(oferta_repository)
    r = client.get(f"/ofertas/{id_oferta}")
    assert r.status_code == 200
    assert r.json()[ID] == id_oferta


def test_detalle_inexistente():
    """Un id que no existe devuelve 404."""
    assert client.get("/ofertas/NO-EXISTE").status_code == 404


def test_id_manipulado():
    """Un id con el prefijo correcto pero mal formado devuelve 404."""
    prefijo = _buscar()[0][ID][:3]
    assert client.get(f"/ofertas/{prefijo}esto-no-es-un-id").status_code == 404


def test_fechas_incoherentes():
    """Una vuelta anterior a la ida devuelve 400."""
    r = client.get("/ofertas", params={**BUSQUEDA, "fecha_ida": "2027-03-14", "fecha_vuelta": "2027-03-10"})
    assert r.status_code == 400


def _ruta_y_fechas(o):
    """Saca (destino, fecha de ida, fecha de vuelta) de una oferta en el formato de esta agencia."""
    ida = "-".join(reversed(o["ida_fecha"].split("/")))
    vuelta = "-".join(reversed(o["vuelta_fecha"].split("/")))
    return o["ruta"].split("-", 1)[1], ida, vuelta


def test_siete_u_ocho_exactas_y_el_resto_alternativas():
    """7 u 8 ofertas son exactamente lo buscado y el resto cambian de destino o de fechas."""
    ofertas = _buscar()
    exactas = [o for o in ofertas if _ruta_y_fechas(o) == ("Roma", "2027-03-10", "2027-03-14")]
    assert len(exactas) in (7, 8)
    for o in ofertas:
        if o not in exactas:
            destino, ida, vuelta = _ruta_y_fechas(o)
            assert destino != "Roma" or ida != "2027-03-10"  # otro destino u otras fechas


def test_el_precio_depende_de_las_personas():
    """Con otro número de personas cambian los ids y siguen saliendo 10 ofertas."""
    con_dos = _buscar()
    con_tres = client.get("/ofertas", params={**BUSQUEDA, "personas": 3}).json()
    assert [o[ID] for o in con_dos] != [o[ID] for o in con_tres]  # el id incluye las personas
    assert len(con_tres) == 10
