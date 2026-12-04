"""Referencias cortas de las ofertas para el modelo.

Los ids de las agencias son cadenas largas (unos 55 caracteres) que codifican la búsqueda, así que las
ofertas de una misma búsqueda solo se diferencian en el prefijo y en el último carácter. El modelo se
equivoca al copiarlas (lo detectó la evaluación: el texto recomendaba una oferta y el id era de otra).

Por eso el modelo nunca ve los ids: ve una referencia corta y muy distinta entre ofertas, por ejemplo
"VY-3fa9c1" (prefijo de la agencia + 6 caracteres de un hash del id). La referencia se calcula a partir del
id, así que no hay que guardar nada: funciona igual en cualquier turno y en cualquier réplica. El código
traduce la referencia al id real al ejecutar detalle_oferta y al leer la respuesta final.
"""

import hashlib
import re

# Una referencia escrita en un texto: prefijo de agencia + 6 caracteres hexadecimales (por ejemplo, TP-7d1710)
PATRON_REF = re.compile(r"\b(?:VY|TP|MT)-[0-9a-f]{6}\b")


def referencia(id_oferta: str) -> str:
    """Referencia corta y estable de una oferta: prefijo de la agencia + 6 caracteres del hash del id."""
    prefijo = id_oferta[:3] if id_oferta[2:3] == "-" else ""
    return prefijo + hashlib.sha256(id_oferta.encode()).hexdigest()[:6]


def tabla(ids) -> dict[str, str]:
    """Referencia -> id, para las ofertas que el modelo ha podido ver."""
    return {referencia(i): i for i in ids}


def refs_en_texto(texto: str) -> list[str]:
    """Referencias que aparecen escritas en un texto (no deberían: son internas)."""
    return PATRON_REF.findall(texto)


def a_id(ref: str, refs: dict[str, str]) -> str:
    """Traduce una referencia al id real. Si el modelo ya ha escrito un id completo, se deja tal cual."""
    return refs.get(ref.strip(), ref.strip())
