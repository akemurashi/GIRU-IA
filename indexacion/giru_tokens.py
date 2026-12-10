"""Registro persistente de tokens de la indexación (GIRU-IA).

GRAIL guarda los tokens en memoria y solo los escribe al terminar; si la
indexación se corta y se retoma, lo ya hecho sale del caché con 0 tokens.
Este módulo escribe cada llamada, en el momento, en
<proyecto>/tokens_indexacion.jsonl. Sumar con indexacion/resumir_tokens.py.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

_ARCHIVO = None
_LOCK = threading.Lock()


def activar(proyecto):
    global _ARCHIVO
    from grail.llm.cost import CostTracker

    _ARCHIVO = Path(proyecto).resolve() / "tokens_indexacion.jsonl"
    original = CostTracker.record
    if getattr(original, "_giru", False):
        return _ARCHIVO

    def record(self, *args, **kw):
        rec = original(self, *args, **kw)
        try:
            linea = json.dumps({
                "t": round(time.time(), 1),
                "tag": rec.tag,
                "modelo": rec.model,
                "entrada": rec.prompt_tokens,
                "salida": rec.completion_tokens,
                "seg": round(rec.duration_s or 0.0, 2),
                "cache": rec.cache_hit,
            }, ensure_ascii=False)
            with _LOCK, _ARCHIVO.open("a", encoding="utf-8") as fh:
                fh.write(linea + "\n")
        except Exception:
            pass
        return rec

    record._giru = True
    CostTracker.record = record
    return _ARCHIVO