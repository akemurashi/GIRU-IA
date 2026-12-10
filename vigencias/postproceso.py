"""
postproceso.py — Relaciones de vigencia a partir del grafo de GIRU-IA.

Qué hace
--------
Durante la indexación, el prompt grafo/prompts/entity_relation.py hace que el
modelo extraiga entidades NORMA y relaciones de vocabulario cerrado entre ellas:
DEROGA, MODIFICA y COMPLEMENTA (además de REFERENCIA y RELATED, que aquí no se usan).
Este script toma ese subgrafo norma->norma y lo convierte en datos de vigencia.

El paso es necesario porque GRAIL v0.1.7 guarda la dirección de cada relación en
orden ALFABÉTICO (el parser hace tuple(sorted((origen, destino)))), no en el
sentido en que la extrajo el modelo. La dirección se reconstruye con tres reglas,
en orden de confianza:

    1. anio        : el decreto más nuevo es el origen              (alta)
    2. descripcion : la norma que es objeto del verbo es el destino  (media)
    3. numero      : mismo año -> el número mayor es el origen       (baja)

Lo que no se puede determinar queda en el reporte para revisión manual; nunca
se adivina. Se descartan normas externas (leyes, DFL, Código del Trabajo) y las
autorreferencias.

Semántica de la salida
----------------------
- Solo DEROGA llena anio_fin. MODIFICA y COMPLEMENTA no terminan la vigencia.
- anio_fin vacío significa "sin derogación conocida en el corpus", NO "vigente".

Solo lee los parquet del run. Escribe en <grafo>/vigencias/:
    vigencias_relaciones.json   pares origen -> efecto -> destino, con evidencia
    vigencias_normas.json       una fila por norma, con anio_fin cuando aplica
    reporte_vigencias.txt       auditoría: conteos, conflictos y descartes

Uso (desde la raíz del repo):
    python vigencias/postproceso.py
    python vigencias/postproceso.py --run grafo/output/runs/2026-12-05T01-05-12-37f8a
    python vigencias/postproceso.py --grafo /ruta/al/grafo --salida /ruta/de/salida
"""

import argparse
import os
import re
import sys
import json
import glob
import unicodedata
from collections import defaultdict

import pandas as pd
from pathlib import Path

GRAFO_DEFECTO = Path(__file__).resolve().parents[1] / "grafo"

VIGENCIA = {"DEROGA", "MODIFICA", "COMPLEMENTA"}

PAT_EXTERNA = re.compile(
    r"\b(DECRETO\s+SUPREMO|DECRETO\s+LEY|D\.?F\.?L\.?|LEY\s+N|LEY\s+\d|"
    r"CODIGO\s+DEL\s+TRABAJO|CONSTITUCION)\b"
)

# verbos cuyo complemento directo es la norma AFECTADA (el destino)
PAT_VERBO = re.compile(
    r"\b(DEROGA(?:SE|R|NSE|NDO)?|DEROGUESE|DEROGANSE|"
    r"DEJA(?:SE|NDO)?\s+SIN\s+EFECTO|DEJASE\s+SIN\s+EFECTO|"
    r"MODIFICA(?:SE|R|NSE|NDO)?|MODIFIQUESE|MODIFICASE|"
    r"REEMPLAZA(?:SE|R|NSE|NDO)?|REEMPLACENSE|REEMPLAZASE|"
    r"SUSTITUYE(?:SE|NSE)?|COMPLEMENTA(?:RIO|RIA|NDO)?)\b"
)

lineas = []


def p(s=""):
    print(s)
    lineas.append(str(s))


def sin_tildes(t):
    t = unicodedata.normalize("NFD", str(t))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def limpiar(t):
    t = sin_tildes(t).upper().strip()
    t = t.replace("N°", "N").replace("Nº", "N").replace("N^", "N")
    return re.sub(r"\s+", " ", t)


def localizar_run(grafo, arg=None):
    """Run indicado, o el que apunta grafo/output/current.json, o el más reciente."""
    if arg:
        return arg
    actual = os.path.join(grafo, "output", "current.json")
    if os.path.exists(actual):
        with open(actual, encoding="utf-8") as fh:
            run_dir = json.load(fh).get("run_dir")
        if run_dir:
            return os.path.join(grafo, run_dir)
    runs = sorted(glob.glob(os.path.join(grafo, "output", "runs", "*")))
    if not runs:
        sys.exit(f"No encuentro {grafo}/output/runs/. Indicar el run con --run.")
    return runs[-1]


def cargar(run, nombre):
    for pth in (os.path.join(run, f"final_{nombre}.parquet"),
                os.path.join(run, f"{nombre}.parquet")):
        if os.path.exists(pth):
            return pd.read_parquet(pth)
    sys.exit(f"No encuentro el parquet de {nombre} en {run}")


def normalizar(t):
    """-> dict(id, anio, numero, externa, serie)"""
    b = limpiar(t)
    if PAT_EXTERNA.search(b):
        return {"id": b, "anio": None, "numero": None, "externa": True, "serie": "EXTERNA"}

    cs = " CS" if re.search(r"\bCS\b", b) else ""

    m = re.search(r"\b(\d{1,3})\s*-\s*D\s*-\s*(\d{2})\b", b)   # 10-D-82
    if m:
        num, aa = int(m.group(1)), int(m.group(2))
        anio = 1900 + aa if aa >= 50 else 2000 + aa
        return {"id": f"DECRETO{cs} {num:03d}/{anio}", "anio": anio,
                "numero": num, "externa": False, "serie": "DECRETO"}

    m = re.search(r"\b(\d{1,4})\s*/\s*(\d{4})\b", b)
    if m:
        num, anio = int(m.group(1)), int(m.group(2))
        if re.search(r"\bD\.?\s*R\.?\b|\bDECRETO\b|\bDR\b", b) or not re.search(r"[A-Z]{4,}", b):
            return {"id": f"DECRETO{cs} {num:03d}/{anio}", "anio": anio,
                    "numero": num, "externa": False, "serie": "DECRETO"}
        base = re.sub(r"\s*\d{1,4}\s*/\s*\d{4}\s*", " ", b).strip()
        return {"id": f"{base} {num:03d}/{anio}".strip(), "anio": anio,
                "numero": num, "externa": False, "serie": "OTRA_CON_ID"}

    return {"id": b, "anio": None, "numero": None, "externa": False, "serie": "NOMBRADA"}


def claves(nombre, info):
    """Formas en que esta norma puede aparecer citada dentro de una descripcion."""
    ks = set()
    if info["anio"] and info["numero"] is not None:
        n, a = info["numero"], info["anio"]
        ks |= {f"{n:03d}/{a}", f"{n}/{a}", f"{n}/{str(a)[2:]}", f"{n:03d}/{str(a)[2:]}"}
    b = limpiar(nombre)
    # numero de reglamento general: "REGLAMENTO GENERAL N 22" -> "GENERAL N 22"
    m = re.search(r"GENERAL\s+N\s*(\d+)", b)
    if m:
        ks.add(f"GENERAL N {m.group(1)}")
        ks.add(f"GENERAL N{m.group(1)}")
    palabras = [w for w in re.findall(r"[A-Z]{4,}", b) if w not in
                {"PRESENTE", "TEXTO", "ARTICULO", "DICHO"}]
    if len(palabras) >= 2:
        ks.add(" ".join(palabras[:3]))
        ks.add(" ".join(palabras[:2]))
    return {k for k in ks if len(k) >= 4}


def pos_en(desc, ks):
    pos = [desc.find(k) for k in ks if k in desc]
    return min(pos) if pos else None


def direccion_por_descripcion(desc, a_nom, a_inf, b_nom, b_inf):
    """Devuelve (origen_nombre, destino_nombre) o None."""
    d = limpiar(desc)
    pa, pb = pos_en(d, claves(a_nom, a_inf)), pos_en(d, claves(b_nom, b_inf))
    if pa is None and pb is None:
        return None
    verbos = [m.end() for m in PAT_VERBO.finditer(d)]
    if not verbos:
        return None
    # el que aparece primero DESPUES de algun verbo es el objeto -> destino
    def dist(pos):
        if pos is None:
            return None
        ds = [pos - v for v in verbos if 0 <= pos - v <= 90]
        return min(ds) if ds else None
    da, db = dist(pa), dist(pb)
    if da is not None and db is None:
        return b_nom, a_nom
    if db is not None and da is None:
        return a_nom, b_nom
    if da is not None and db is not None:
        return (b_nom, a_nom) if da < db else (a_nom, b_nom)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grafo", default=str(GRAFO_DEFECTO),
                    help="carpeta del proyecto GRAIL (por defecto <repo>/grafo)")
    ap.add_argument("--run", default=None,
                    help="carpeta del run (por defecto la de output/current.json)")
    ap.add_argument("--salida", default=None,
                    help="carpeta de salida (por defecto <grafo>/vigencias)")
    args = ap.parse_args()
    run = localizar_run(args.grafo, args.run)
    salida_dir = args.salida or os.path.join(args.grafo, "vigencias")
    os.makedirs(salida_dir, exist_ok=True)
    p(f"POSTPROCESO DE VIGENCIAS — run: {run}")
    p("=" * 78)

    ent = cargar(run, "entities")
    rel = cargar(run, "relationships")

    titulos = set(ent["title"].dropna().astype(str))
    normas = set(ent.loc[ent["type"].astype(str).str.upper() == "NORMA", "title"]
                 .dropna().astype(str))
    info = {t: normalizar(t) for t in normas}

    vig = rel[rel["relationship_type"].isin(VIGENCIA)].copy()
    vig = vig[vig["source"].astype(str).isin(titulos) & vig["target"].astype(str).isin(titulos)]
    vig = vig[vig["source"].astype(str).isin(normas) & vig["target"].astype(str).isin(normas)]

    salida, descartes = [], []
    cuenta = defaultdict(int)

    for _, r in vig.iterrows():
        a, b = str(r["source"]), str(r["target"])
        ia, ib = info[a], info[b]
        tipo = r["relationship_type"]
        desc = str(r.get("description", ""))

        if ia["externa"] or ib["externa"]:
            descartes.append(("externa", tipo, a, b, desc))
            cuenta["externa"] += 1
            continue
        if ia["id"] == ib["id"]:
            descartes.append(("autorreferencia", tipo, a, b, desc))
            cuenta["autorreferencia"] += 1
            continue

        origen = destino = metodo = None

        if ia["anio"] and ib["anio"] and ia["anio"] != ib["anio"]:
            origen, destino = (a, b) if ia["anio"] > ib["anio"] else (b, a)
            metodo, conf = "anio", "alta"
        else:
            par = direccion_por_descripcion(desc, a, ia, b, ib)
            if par:
                origen, destino = par
                metodo, conf = "descripcion", "media"
            elif ia["anio"] and ib["anio"] and ia["numero"] is not None and ib["numero"] is not None:
                origen, destino = (a, b) if ia["numero"] > ib["numero"] else (b, a)
                metodo, conf = "numero", "baja"
            else:
                descartes.append(("direccion_no_determinada", tipo, a, b, desc))
                cuenta["no_determinada"] += 1
                continue

        io, idd = info[origen], info[destino]
        cuenta[metodo] += 1
        salida.append({
            "origen": io["id"], "origen_literal": origen, "anio_origen": io["anio"],
            "efecto": tipo,
            "destino": idd["id"], "destino_literal": destino, "anio_destino": idd["anio"],
            "metodo_direccion": metodo, "confianza": conf,
            "evidencia": desc[:300],
        })

    # --- conflictos de tipo sobre el mismo par ---------------------------
    por_par = defaultdict(list)
    for s in salida:
        por_par[(s["origen"], s["destino"])].append(s)
    conflictos = {k: v for k, v in por_par.items()
                  if len({x["efecto"] for x in v}) > 1}
    for k, v in conflictos.items():
        for x in v:
            x["conflicto_de_tipo"] = sorted({y["efecto"] for y in v})

    # --- tabla por norma -------------------------------------------------
    todas = {}
    for s in salida:
        for lado in ("origen", "destino"):
            i = info[s[f"{lado}_literal"]]
            todas.setdefault(i["id"], {
                "norma_id": i["id"], "anio": i["anio"], "serie": i["serie"],
                "anio_fin": None, "derogada_por": None,
                "metodo_direccion": None, "confianza": None,
                "modificada_por": [], "complementada_por": [],
            })
    for s in salida:
        d = todas[s["destino"]]
        if s["efecto"] == "DEROGA":
            if d["anio_fin"] is None or (s["anio_origen"] or 0) < (d["anio_fin"] or 9999):
                d["anio_fin"] = s["anio_origen"]
                d["derogada_por"] = s["origen"]
                d["metodo_direccion"] = s["metodo_direccion"]
                d["confianza"] = s["confianza"]
        elif s["efecto"] == "MODIFICA":
            d["modificada_por"].append(s["origen"])
        else:
            d["complementada_por"].append(s["origen"])

    # --- informe ---------------------------------------------------------
    p(f"\npares de vigencia procesados : {len(vig)}")
    p("\nDIRECCION RESUELTA POR:")
    for k in ("anio", "descripcion", "numero"):
        p(f"  {k:12s}: {cuenta[k]:4d}")
    p("\nDESCARTADOS:")
    for k in ("externa", "autorreferencia", "no_determinada"):
        p(f"  {k:24s}: {cuenta[k]:4d}")

    p(f"\nrelaciones en el entregable  : {len(salida)}")
    p(f"normas distintas             : {len(todas)}")
    con_fin = [t for t in todas.values() if t["anio_fin"]]
    p(f"normas con anio_fin          : {len(con_fin)}")
    p(f"normas sin derogacion conocida: {len(todas) - len(con_fin)}")

    p("\nnormas con anio_fin, por confianza de la direccion:")
    for c in ("alta", "media", "baja"):
        p(f"  {c:6s}: {sum(1 for t in con_fin if t['confianza'] == c):4d}")

    p(f"\nPARES CON CONFLICTO DE TIPO: {len(conflictos)}")
    for (o, d), v in conflictos.items():
        p(f"  {o} -> {d} : {sorted({x['efecto'] for x in v})}")

    p(f"\n\nDESCARTES PARA REVISION MANUAL [{len(descartes)}]")
    p("-" * 78)
    for motivo, tipo, a, b, desc in descartes:
        p(f"  [{motivo}] {a[:38]:38s} --{tipo:11s}--> {b[:38]}")
        p(f"      {desc[:150]}")

    p(f"\n\nDIRECCION POR DESCRIPCION — REVISAR UNA MUESTRA [{cuenta['descripcion']}]")
    p("-" * 78)
    for s in [x for x in salida if x["metodo_direccion"] == "descripcion"][:40]:
        p(f"  {s['origen'][:38]:38s} --{s['efecto']:11s}--> {s['destino'][:38]}")
        p(f"      {s['evidencia'][:150]}")

    def ruta(nombre):
        return os.path.join(salida_dir, nombre)

    with open(ruta("vigencias_relaciones.json"), "w", encoding="utf-8") as fh:
        json.dump(salida, fh, ensure_ascii=False, indent=2)
    with open(ruta("vigencias_normas.json"), "w", encoding="utf-8") as fh:
        json.dump(sorted(todas.values(), key=lambda x: x["norma_id"]),
                  fh, ensure_ascii=False, indent=2)
    with open(ruta("reporte_vigencias.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lineas))

    print(f"\n\nEscritos en {salida_dir}: vigencias_relaciones.json, "
          "vigencias_normas.json, reporte_vigencias.txt")


if __name__ == "__main__":
    main()