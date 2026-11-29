"""Traducción de titulares al castellano con caché.

Usa el traductor gratuito de Google a través de la librería deep-translator
(sin clave). Cada titular se traduce una sola vez y se guarda en
datos/traducciones.json, así que cada noche solo se traducen los nuevos.
Si el traductor falla, el titular se queda en inglés y se reintenta otro día.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent / "datos" / "traducciones.json"
LOTE = 40


def cargar() -> dict:
    try:
        return json.loads(CACHE.read_text())
    except Exception:
        return {}


def guardar(cache: dict, vigentes: set[str]) -> None:
    """Guarda solo los titulares que siguen en uso, para que el archivo no crezca sin fin."""
    CACHE.write_text(json.dumps({k: v for k, v in cache.items() if k in vigentes}, ensure_ascii=False, indent=0))


def traducir(textos: list[str], cache: dict, traductor=None) -> dict:
    pendientes = [t for t in dict.fromkeys(textos) if t and t not in cache]
    if not pendientes:
        return cache
    if traductor is None:
        try:
            from deep_translator import GoogleTranslator
            g = GoogleTranslator(source="en", target="es")
            traductor = g.translate_batch
        except Exception as e:
            print(f"Traductor no disponible: {e}")
            return cache
    hechos = 0
    for i in range(0, len(pendientes), LOTE):
        lote = pendientes[i:i + LOTE]
        try:
            resultado = traductor(lote)
        except Exception as e:
            print(f"Fallo traduciendo un lote ({e}); se reintentará mañana")
            time.sleep(2)
            continue
        for original, es in zip(lote, resultado):
            if es and es.strip() and es.strip() != original:
                cache[original] = es.strip()
                hechos += 1
        time.sleep(0.5)
    print(f"Traducidos {hechos} de {len(pendientes)} titulares nuevos")
    return cache
