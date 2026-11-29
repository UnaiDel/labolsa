"""Traducción de titulares al castellano con caché.

Usa el traductor gratuito de Google a través de la librería deep-translator
(sin clave). Cada titular se traduce una sola vez y se guarda en
datos/traducciones.json, así que cada noche solo se traducen los nuevos.
Si el traductor falla, el titular se queda en inglés y se reintenta otro día.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "datos" / "traducciones.json"


def cargar() -> dict:
    try:
        return json.loads(CACHE.read_text())
    except Exception:
        return {}


def guardar(cache: dict, vigentes: set[str]) -> None:
    """Guarda solo los titulares que siguen en uso, para que el archivo no crezca sin fin."""
    CACHE.write_text(json.dumps({k: v for k, v in cache.items() if k in vigentes}, ensure_ascii=False, indent=0))


def _lotes(textos: list[str], max_chars: int = 4000):
    """Agrupa titulares en bloques de texto de menos de `max_chars`, uno por línea."""
    lote, largo = [], 0
    for t in textos:
        t1 = " ".join(t.split())
        if lote and largo + len(t1) + 1 > max_chars:
            yield lote
            lote, largo = [], 0
        lote.append(t1)
        largo += len(t1) + 1
    if lote:
        yield lote


def traducir(textos: list[str], cache: dict, traductor=None) -> dict:
    """Traduce los textos que no estén en caché.

    Se envía un bloque de muchos titulares por petición (uno por línea), para no
    pasar del límite de peticiones por segundo del traductor gratuito.
    `traductor` recibe un texto y devuelve su traducción (inyectable en las pruebas).
    """
    pendientes = [t for t in dict.fromkeys(textos) if t and t not in cache]
    if not pendientes:
        return cache
    if traductor is None and not os.environ.get("TRADUCIR"):
        # Desactivado (29-11-2026): el traductor gratuito bloquea a GitHub y Unai
        # prefirió el botón «Traducir» de la web. Se activa con TRADUCIR=1.
        return cache
    if traductor is None:
        try:
            from deep_translator import GoogleTranslator
            traductor = GoogleTranslator(source="en", target="es").translate
        except Exception as e:
            print(f"Traductor no disponible: {e}")
            return cache
    originales = {" ".join(t.split()): t for t in pendientes}
    hechos, fallos = 0, 0
    for lote in _lotes(list(originales)):
        try:
            resultado = traductor("\n".join(lote))
            lineas = [x.strip() for x in (resultado or "").split("\n")]
        except Exception as e:
            fallos += 1
            print(f"Fallo traduciendo un bloque ({str(e)[:80]}); se reintentará mañana")
            if fallos >= 3:
                break
            time.sleep(5)
            continue
        if len(lineas) != len(lote):
            # El traductor juntó o partió líneas: no sabemos emparejarlas, se reintenta mañana.
            continue
        for original, es in zip(lote, lineas):
            if es and es != original:
                cache[originales[original]] = es
                hechos += 1
        time.sleep(1.5)
    print(f"Traducidos {hechos} de {len(pendientes)} textos nuevos")
    return cache
