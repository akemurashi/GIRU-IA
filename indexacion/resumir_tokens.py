"""Suma los tokens de una indexación a partir de tokens_indexacion.jsonl.

Uso:
    python indexacion/resumir_tokens.py grafo/tokens_indexacion.jsonl [--csv tokens_por_etapa.csv]

Cuenta solo llamadas reales (las del caché vienen con 0 tokens y se informan
aparte). Los tokens son los que reporta Ollama con el tokenizador de Qwen 2.5;
con otro proveedor y otro modelo el conteo cambia algo.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ETAPAS = {
    "entity_extraction": "Extracción de entidades y relaciones",
    "summarize_description": "Resumen de descripciones",
    "entity_dedup": "Deduplicación de entidades",
    "community_report": "Reportes de comunidad",
    "json_correction": "Corrección de JSON (reportes)",
    "entity_embedding": "Embeddings de entidades",
    "entity_name_embedding": "Embeddings de nombres de entidades",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archivo", type=Path)
    ap.add_argument("--csv", type=Path)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    por = defaultdict(lambda: {"llamadas": 0, "entrada": 0, "salida": 0, "cache": 0, "modelo": set()})
    t0 = t1 = None
    for linea in a.archivo.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        r = json.loads(linea)
        b = por[r.get("tag") or "<sin etiqueta>"]
        b["modelo"].add(r.get("modelo"))
        if r.get("cache"):
            b["cache"] += 1
            continue
        b["llamadas"] += 1
        b["entrada"] += r.get("entrada", 0)
        b["salida"] += r.get("salida", 0)
        t0 = r["t"] if t0 is None else min(t0, r["t"])
        t1 = r["t"] if t1 is None else max(t1, r["t"])

    filas = []
    print(f"{'Etapa':44s} {'llamadas':>9s} {'entrada':>13s} {'salida':>12s} {'prom.ent':>9s} {'prom.sal':>9s} {'caché':>6s}")
    for tag, b in sorted(por.items(), key=lambda kv: -kv[1]["entrada"]):
        n = b["llamadas"] or 1
        nombre = ETAPAS.get(tag, tag)
        print(f"{nombre[:44]:44s} {b['llamadas']:9d} {b['entrada']:13,d} {b['salida']:12,d} "
              f"{b['entrada'] // n:9,d} {b['salida'] // n:9,d} {b['cache']:6d}")
        filas.append([tag, nombre, ", ".join(sorted(m for m in b["modelo"] if m)), b["llamadas"],
                      b["entrada"], b["salida"], b["entrada"] // n, b["salida"] // n, b["cache"]])

    llm = [v for k, v in por.items() if "embed" not in k]
    emb = [v for k, v in por.items() if "embed" in k]
    te, ts = sum(v["entrada"] for v in llm), sum(v["salida"] for v in llm)
    print(f"\nLLM:        {te:,} tokens de entrada + {ts:,} de salida = {te + ts:,}")
    print(f"Embeddings: {sum(v['entrada'] for v in emb):,} tokens")
    cache = sum(v["cache"] for v in por.values())
    if cache:
        print(f"Llamadas desde caché (0 tokens, no suman): {cache}")
    if t0 and t1:
        print(f"Tramo cubierto: {(t1 - t0) / 3600:.1f} h")

    if a.csv:
        with a.csv.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["tag", "etapa", "modelo", "llamadas", "tokens_entrada", "tokens_salida",
                        "promedio_entrada", "promedio_salida", "desde_cache"])
            w.writerows(filas)
        print(f"CSV: {a.csv}")


if __name__ == "__main__":
    main()