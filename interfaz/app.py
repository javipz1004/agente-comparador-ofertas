"""Interfaz de chat para probar el agente: se ejecuta en local y llama a POST /chat del agente (en Azure o en local).

Ejecutar desde la raíz del proyecto:  streamlit run interfaz/app.py   → http://localhost:8501
Configuración en interfaz/.env: URL_AGENTE y API_KEY_AGENTE (la clave viaja en la cabecera X-API-Key).
La conversación se guarda solo en la sesión del navegador: el agente no tiene estado y recibe el historial
en cada petición, igual que cualquier otro cliente.
"""

import os
from pathlib import Path

import httpx
import streamlit as st
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")
URL_AGENTE = os.getenv("URL_AGENTE", "http://localhost:8000").rstrip("/")
API_KEY = os.getenv("API_KEY_AGENTE", "")
TIMEOUT_S = 120  # la primera petición tras un rato sin uso incluye el arranque de las apps en Azure

EJEMPLOS = [
    "Quiero ir de Madrid a Roma del 10 al 15 de marzo de 2027, somos 2, menos de 600 euros",
    "Barcelona a Londres del 5 al 9 de abril de 2027, 1 persona, vuelo directo",
    "Quiero ir a París",
]

st.set_page_config(page_title="Comparador de ofertas de viaje", page_icon="✈️", layout="wide")


def llamar_agente(mensaje: str, historial: list[dict]) -> dict:
    """POST /chat con el mensaje y el historial. Lanza RuntimeError con un texto claro si algo falla."""
    try:
        r = httpx.post(
            f"{URL_AGENTE}/chat",
            json={"mensaje": mensaje, "historial": historial},
            headers={"X-API-Key": API_KEY},
            timeout=TIMEOUT_S,
        )
    except httpx.TimeoutException as e:
        raise RuntimeError(f"El agente no ha respondido en {TIMEOUT_S} s. Vuelve a intentarlo.") from e
    except httpx.HTTPError as e:
        raise RuntimeError(f"No se puede conectar con el agente en {URL_AGENTE}: {e}") from e
    if r.status_code == 401:
        raise RuntimeError("API key incorrecta: revisa API_KEY_AGENTE en interfaz/.env.")
    if r.status_code == 503:
        raise RuntimeError("El modelo de Azure OpenAI no está disponible ahora mismo. Inténtalo en un momento.")
    if r.status_code == 422:
        raise RuntimeError(f"Petición no válida: {r.text}")
    r.raise_for_status()
    return r.json()


def mostrar_ofertas(ofertas: list[dict], verificacion: dict | None) -> None:
    """Tabla con las ofertas devueltas por el agente (la primera es la recomendada en una recomendación)."""
    if not ofertas:
        return
    filas = []
    for i, o in enumerate(ofertas, start=1):
        fila = {
            "N.º": i,
            "Agencia": o["agencia"],
            "Aerolínea": o["aerolinea"],
            "Ida": f'{o["fecha_ida"]} {o["hora_ida"]}',
            "Vuelta": f'{o["fecha_vuelta"]} {o["hora_vuelta"]}',
            "Directo": "Sí" if o["directo"] else "No",
            "Personas": o["pasajeros"],
            "Precio total (€)": f'{o["precio_total_eur"]:.2f}',
        }
        if not o["coincide_con_busqueda"]:
            fila["Nota"] = "Otras fechas o destino"
        if o.get("equipaje"):
            fila["Equipaje"] = o["equipaje"]
        if o.get("cancelacion"):
            fila["Cancelación"] = o["cancelacion"]
        filas.append(fila)
    st.dataframe(filas, hide_index=True, width="stretch")
    if verificacion and verificacion.get("es_la_mejor") is not None:
        if verificacion["es_la_mejor"]:
            st.caption(f'✅ Verificado por el código: es la mejor ({verificacion["criterio"]}) '
                       f'entre {verificacion["ofertas_comparadas"]} ofertas.')
        else:
            st.caption(f'⚠️ El código ha encontrado otra mejor: {verificacion["diferencia_eur"]:+.2f} €.')


def mostrar_respuesta(datos: dict) -> None:
    """Texto, ofertas, avisos y métricas de una respuesta del agente."""
    st.markdown(datos["respuesta"])
    mostrar_ofertas(datos.get("ofertas", []), datos.get("verificacion"))
    if datos.get("agencias_sin_respuesta"):
        st.warning("Sin respuesta de: " + ", ".join(datos["agencias_sin_respuesta"]))
    uso = datos.get("uso")
    if uso:
        herramientas = ", ".join(datos.get("herramientas_usadas", [])) or "ninguna"
        st.caption(
            f'{datos["tipo"]} · herramientas: {herramientas} · {uso["tiempo_respuesta_s"]:.1f} s · '
            f'{uso["tokens_entrada"] + uso["tokens_salida"]} tokens · {uso["coste_estimado_usd"]:.4f} $ · '
            f'{uso["llamadas_modelo"]} llamadas al modelo'
        )


# --- Estado de la sesión: lo que se ve en pantalla y el historial que se reenvía al agente ---
if "turnos" not in st.session_state:
    st.session_state.turnos = []  # [{"rol": "usuario"|"asistente", "texto": ..., "datos": respuesta completa}]
    st.session_state.historial = []  # el campo "historial" que devuelve el agente

with st.sidebar:
    st.header("✈️ Comparador")
    st.caption(f"Agente: {URL_AGENTE}")
    if not API_KEY:
        st.error("Falta API_KEY_AGENTE en interfaz/.env")
    if st.button("Nueva conversación", width="stretch"):
        st.session_state.turnos, st.session_state.historial = [], []
        st.rerun()
    st.subheader("Ejemplos")
    for ejemplo in EJEMPLOS:
        if st.button(ejemplo, width="stretch"):
            st.session_state.pendiente = ejemplo
            st.rerun()
    coste = st.empty()  # se rellena al final, cuando ya está incluida la última respuesta

st.title("Comparador de ofertas de viaje")
st.caption("Busca vuelos de ida y vuelta en tres agencias y te recomienda la mejor oferta.")

for turno in st.session_state.turnos:
    with st.chat_message("user" if turno["rol"] == "usuario" else "assistant"):
        if turno.get("datos"):
            mostrar_respuesta(turno["datos"])
        else:
            st.markdown(turno["texto"])

mensaje = st.chat_input("¿A dónde quieres viajar?") or st.session_state.pop("pendiente", None)
if mensaje:
    st.session_state.turnos.append({"rol": "usuario", "texto": mensaje})
    with st.chat_message("user"):
        st.markdown(mensaje)
    with st.chat_message("assistant"):
        with st.spinner("Buscando en las agencias…"):
            try:
                datos = llamar_agente(mensaje, st.session_state.historial)
            except RuntimeError as e:
                st.error(str(e))
                st.session_state.turnos.pop()  # el mensaje no llegó: se puede volver a enviar
                st.stop()
        mostrar_respuesta(datos)
    st.session_state.turnos.append({"rol": "asistente", "texto": datos["respuesta"], "datos": datos})
    st.session_state.historial = datos["historial"]

total = sum(t["datos"]["uso"]["coste_estimado_usd"] for t in st.session_state.turnos if t.get("datos"))
coste.caption(f"Coste de la conversación: {total:.4f} $")
