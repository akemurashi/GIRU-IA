"""Verifica y empaqueta la indexación final de GIRU-IA para entregarla al equipo.

El paquete es un .zip con rutas relativas a la raíz del repo, de modo que basta
descomprimirlo ahí:

    grafo/output/current.json
    grafo/output/runs/<run_id>/...        (parquet, manifest, summary)
    grafo/lancedb/...                     (vectores de entidades de GRAIL)
    grafo/mapping.json
    buscador/lancedb_buscador/...         (índice de trozos de /buscar)
    grafo/vigencias/...                   (salida de vigencias/postproceso.py, si existe)
    grafo/input/...                       (corpus .md, solo con --con-corpus)
    INDICE.json                           (qué es, de cuándo, conteos y sha256)

Uso:
    python indexacion/empaquetar_indice.py --grafo <carpeta_grafo> --buscador <carpeta_buscador>
    python indexacion/empaquetar_indice.py --grafo ... --buscador ... --solo-verificar

Opciones:
    --salida ARCHIVO.zip   (por defecto indice_GIRU-IA_<run_id>.zip junto al repo)
    --con-graphml          incluye entity_relationship_graph.graphml (~110 MB; solo
                           sirve para visualizar, la API no lo usa)
    --cache-emb CARPETA    incluye los vectores del corpus guardados con
                           GIRU_CACHE_EMB_DIR (acelera el primer arranque en CPU)
    --con-corpus           incluye grafo/input (los .md). La API responde sin él, pero
                           hace falta para reindexar, regenerar el buscador o las
                           familias de versiones. Recomendado en la entrega al equipo.

No modifica nada: solo lee y escribe el .zip.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime
from pathlib import Path

EXCLUIR_SIEMPRE = {"partial_nodes.parquet", "partial_text_units.parquet"}


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as fh:
        for bloque in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def verificar(grafo: Path, buscador: Path) -> tuple[dict, list[str]]:
    """Devuelve (info, problemas). Problemas vacío = listo para entregar."""
    import pandas as pd

    problemas: list[str] = []
    info: dict = {}

    actual = grafo / "output" / "current.json"
    if not actual.exists():
        return info, [f"No existe {actual}: ¿se indexó este proyecto?"]
    cur = json.loads(actual.read_text(encoding="utf-8"))
    run_dir = grafo / cur["run_dir"]
    info["run_id"] = cur["run_id"]
    if not run_dir.exists():
        return info, [f"current.json apunta a {run_dir}, que no existe"]

    resumen = run_dir / "summary.json"
    if resumen.exists():
        s = json.loads(resumen.read_text(encoding="utf-8"))
        info["conteos"] = s.get("counts", {})
        info["duracion_min"] = round(s.get("duration_s", 0) / 60)
        if not s.get("ok", False):
            problemas.append("summary.json dice ok=false: la indexación no terminó bien")

    for nombre in ("final_docs", "final_text_units", "final_entities",
                   "final_relationships", "final_communities", "final_community_reports"):
        if not (run_dir / f"{nombre}.parquet").exists():
            problemas.append(f"falta {nombre}.parquet en el run")

    tu_ruta = run_dir / "final_text_units.parquet"
    if tu_ruta.exists():
        tu = pd.read_parquet(tu_ruta, columns=["id", "text", "document_ids"])
        cruzan = int((tu["document_ids"].apply(len) > 1).sum())
        con_marcador = int(tu["text"].str.startswith("[DOCUMENTO:").sum())
        info["troceo"] = {"trozos": len(tu), "trozos_que_cruzan_documentos": cruzan,
                          "trozos_con_marcador": con_marcador}
        if cruzan:
            problemas.append(f"{cruzan} trozos mezclan documentos: ¿se indexó sin indexar.py?")

    rel_ruta = run_dir / "final_relationships.parquet"
    ent_ruta = run_dir / "final_entities.parquet"
    if rel_ruta.exists() and ent_ruta.exists():
        nombres = set(pd.read_parquet(ent_ruta, columns=["name"])["name"])
        rel = pd.read_parquet(rel_ruta, columns=["source", "target", "relationship_type"])
        colgando = int((~rel["source"].isin(nombres) | ~rel["target"].isin(nombres)).sum())
        info["relaciones_colgando"] = colgando
        if "relationship_type" in rel.columns:
            info["relaciones_por_tipo"] = rel["relationship_type"].value_counts().to_dict()

    lancedb = grafo / "lancedb"
    if not lancedb.exists() or not any(lancedb.iterdir()):
        problemas.append(f"falta {lancedb} (vectores de entidades)")
    else:
        try:
            import lancedb as ldb
            db = ldb.connect(str(lancedb))
            tablas = list(db.table_names())
            info["lancedb_grafo"] = tablas
            for t in tablas:
                df = db.open_table(t).to_pandas()
                vec = [c for c in df.columns if "vector" in c.lower()]
                if not vec:
                    problemas.append(f"la tabla {t} de lancedb no tiene vectores (correr reparar.py)")
        except Exception as exc:  # noqa: BLE001
            problemas.append(f"no se pudo abrir {lancedb}: {exc}")

    lb = buscador / "lancedb_buscador"
    if not lb.exists():
        problemas.append(f"falta {lb} (índice de /buscar)")
    else:
        try:
            import lancedb as ldb
            info["buscador_trozos"] = ldb.connect(str(lb)).open_table("chunks").count_rows()
        except Exception as exc:  # noqa: BLE001
            problemas.append(f"no se pudo abrir la tabla chunks de {lb}: {exc}")

    return info, problemas


def archivos(grafo: Path, buscador: Path, run_id: str, con_graphml: bool,
             cache_emb: Path | None, con_corpus: bool = False) -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    out.append((grafo / "output" / "current.json", "grafo/output/current.json"))
    run_dir = grafo / "output" / "runs" / run_id
    for f in sorted(run_dir.iterdir()):
        if f.is_file() and f.name not in EXCLUIR_SIEMPRE and (con_graphml or f.suffix != ".graphml"):
            out.append((f, f"grafo/output/runs/{run_id}/{f.name}"))
    if (grafo / "mapping.json").exists():
        out.append((grafo / "mapping.json", "grafo/mapping.json"))
    for base, prefijo in ((grafo / "lancedb", "grafo/lancedb"),
                          (buscador / "lancedb_buscador", "buscador/lancedb_buscador")):
        for f in sorted(base.rglob("*")):
            if f.is_file():
                out.append((f, f"{prefijo}/{f.relative_to(base).as_posix()}"))
    if cache_emb and cache_emb.exists():
        for f in sorted(cache_emb.glob("*.npy")):
            out.append((f, f"grafo/cache_emb/{f.name}"))
    carpetas = [(grafo / "vigencias", "grafo/vigencias")]
    if con_corpus:
        carpetas.append((grafo / "input", "grafo/input"))
    for base, prefijo in carpetas:
        if base.exists():
            for f in sorted(base.rglob("*")):
                if f.is_file():
                    out.append((f, f"{prefijo}/{f.relative_to(base).as_posix()}"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grafo", required=True, type=Path)
    ap.add_argument("--buscador", required=True, type=Path)
    ap.add_argument("--salida", type=Path)
    ap.add_argument("--con-graphml", action="store_true")
    ap.add_argument("--cache-emb", type=Path)
    ap.add_argument("--con-corpus", action="store_true")
    ap.add_argument("--solo-verificar", action="store_true")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    grafo, buscador = a.grafo.resolve(), a.buscador.resolve()
    info, problemas = verificar(grafo, buscador)
    print(json.dumps(info, ensure_ascii=False, indent=2, default=str))
    if problemas:
        print("\nPROBLEMAS:")
        for p in problemas:
            print("  -", p)
        print("\nNo se empaqueta hasta resolverlos.")
        return 1
    print("\nVerificación OK.")
    if a.solo_verificar:
        return 0

    lista = archivos(grafo, buscador, info["run_id"], a.con_graphml, a.cache_emb, a.con_corpus)
    salida = a.salida or Path.cwd() / f"indice_GIRU-IA_{info['run_id']}.zip"

    try:
        import yaml
        cfg = yaml.safe_load((grafo / "grail.yaml").read_text(encoding="utf-8"))
        modelos = {"indexacion": cfg.get("llm", {}).get("model"),
                   "embeddings": cfg.get("embeddings", {}).get("model"),
                   "consultas": cfg.get("search", {}).get("local_search_model")}
    except Exception:  # noqa: BLE001
        modelos = {}
    try:
        from importlib.metadata import version
        v_grail = version("graphgrail")
    except Exception:  # noqa: BLE001
        v_grail = "?"

    manifiesto = {
        "proyecto": "GIRU-IA",
        "empaquetado": datetime.now().isoformat(timespec="seconds"),
        "grail": v_grail,
        "modelos": modelos,
        **info,
        "archivos": [],
    }
    salida.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(salida, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for origen, destino in lista:
            z.write(origen, destino)
            manifiesto["archivos"].append({"ruta": destino, "bytes": origen.stat().st_size,
                                           "sha256": sha256(origen)})
        z.writestr("INDICE.json", json.dumps(manifiesto, ensure_ascii=False, indent=2, default=str))
    total = sum(f["bytes"] for f in manifiesto["archivos"])
    print(f"\nPaquete: {salida}")
    print(f"  {len(lista)} archivos, {total / 1e6:.0f} MB sin comprimir, "
          f"{salida.stat().st_size / 1e6:.0f} MB comprimido")
    return 0


if __name__ == "__main__":
    sys.exit(main())
