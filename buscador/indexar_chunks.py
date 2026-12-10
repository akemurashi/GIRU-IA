"""
indexar_chunks.py — Índice fino de chunks para /buscar (GIRU-IA).
 
Independiente de GRAIL: lee los .md de Chandra directamente, los corta por
artículo (y el preámbulo REF/VISTOS/DECRETO como bloque propio), antepone el
título del documento a cada chunk, embebe con bge-m3 por la ruta NATIVA de
Ollama (/api/embed) y guarda la tabla "chunks" en LanceDB.
 
Uso (desde la carpeta del proyecto, con el .venv):
    ..\\.venv\\Scripts\\python.exe indexar_chunks.py input            # corta + embebe + guarda
    ..\\.venv\\Scripts\\python.exe indexar_chunks.py input --solo-cortar  # solo revisa el corte (sin Ollama)
 
No modifica los archivos de input/: solo los lee.
"""
from __future__ import annotations
 
import argparse
import os
import html
import json
import re
from pathlib import Path
 
# ----------------------------------------------------------------- parámetros
MAX_PALABRAS = 350      # tamaño máximo de un chunk (~450-500 tokens)
SOLAPE_PALABRAS = 60    # solape al partir un artículo largo
MIN_PALABRAS = 40       # secciones más chicas se fusionan con la siguiente
MODELO = "bge-m3"
OLLAMA = os.getenv("GIRU_OLLAMA", "http://localhost:11434").rstrip("/") + "/api/embed"
LOTE = 32
 
# ----------------------------------------------------------------- limpieza
RE_ARTICULO = re.compile(
    r"^\s*(?:#+\s*)?\**\s*(?:ART[ÍI]CULO|Art[íi]culo|ART\.|Art\.)\s*(\d+)\s*[°º]?",
)
RE_TITULO = re.compile(
    r"^\s*(?:#+\s*)?\**\s*(?:T\s*[ÍI]\s*T\s*U\s*L\s*O\b|[IVXL]+\.\s+[A-ZÁÉÍÓÚÑ])"
)
RE_TITULO_ESPACIADO = re.compile(r"T\s*[ÍI]\s*T\s*U\s*L\s*O")
RE_INDICE = re.compile(r"<table[^>]*>(?:(?!</table>).)*?(?:Tabla de contenido|[ÍI]ndice)(?:(?!</table>).)*?</table>",
                       re.S | re.I)
RE_IMAGEN = re.compile(r"!\[[^\]]*\]\([^)]*\)")        # ![Logo ...](x.webp)
RE_FIRMA_EN = re.compile(                             # descripciones en inglés que agrega Chandra
    r"\b(?:A|An)\s+(?:handwritten|signature|stamp|official|circular|rectangular|blue|black)\b[^\n#]*")
RE_HEADING_PEGADO = re.compile(r"(?<=[^\s#])(#{1,6}\s)")  # "...Consejo.## TITULO II"
RE_ART_PEGADO = re.compile(                           # "...Sección.Art. 17" / "...éste.TITULO VI"
    r"(?<=[.;:])(?=\**\s*(?:(?:ART\.|Art\.|ART[ÍI]CULO|Art[íi]culo)\s*\d|T[ÍI]TULO\s+[IVXL]+\b))")
RE_DISTRIBUCION = re.compile(r"^\s*\d+\.\s+\d+\.\s")   # "12. 12. Dirección de ..." (lista de distribución)
RE_TABLA_FILA = re.compile(r"</tr>", re.I)
RE_TABLA_CELDA = re.compile(r"</t[dh]>", re.I)
RE_TAG = re.compile(r"<[^>]+>")
 
 
def leer_frontmatter(texto: str) -> tuple[dict, str]:
    meta: dict = {}
    if texto.startswith("---"):
        fin = texto.find("\n---", 3)
        if fin != -1:
            for linea in texto[3:fin].splitlines():
                if ":" in linea:
                    k, v = linea.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"')
            texto = texto[fin + 4:]
    return meta, texto
 
 
def normalizar(texto: str) -> str:
    """Arregla artefactos de Chandra antes de cortar."""
    texto = RE_IMAGEN.sub("", texto)
    texto = RE_INDICE.sub("\n", texto)             # fuera tablas de contenido
    texto = RE_HEADING_PEGADO.sub(r"\n\1", texto)  # primero separar lo pegado...
    texto = RE_ART_PEGADO.sub("\n", texto)
    texto = RE_FIRMA_EN.sub("", texto)             # ...y recién después borrar firmas (no se lleva artículos)
    return tablas_a_texto(texto)
 
 
def tablas_a_texto(texto: str) -> str:
    texto = RE_TABLA_FILA.sub("\n", texto)
    texto = RE_TABLA_CELDA.sub(" | ", texto)
    texto = re.sub(r"<br\s*/?>", " ", texto, flags=re.I)
    return html.unescape(RE_TAG.sub("", texto))
 
 
def limpiar_linea(linea: str) -> str:
    linea = re.sub(r"^#+\s*", "", linea)
    linea = linea.replace("**", "").replace("\\$", "$")
    linea = RE_TITULO_ESPACIADO.sub("TÍTULO", linea)
    return linea.strip(" |")
 
 
# ----------------------------------------------------------------- corte
def corregir_numero(n: int, anterior: int) -> int:
    """El OCR antiguo lee 'º' como 9 o 0: 'Art. 31º' -> 319, 'Art. 6º' -> 69.
    Si n rompe la secuencia pero n//10 la continúa (y termina en 9 o 0), se corrige."""
    if n >= 10 and n != anterior + 1 and n % 10 in (0, 9) and n // 10 == anterior + 1:
        return n // 10
    return n
 
 
def secciones(cuerpo: str) -> list[dict]:
    """Divide el cuerpo en: preámbulo + un bloque por artículo."""
    out, actual, titulo_vigente = [], {"etiqueta": "Encabezado", "lineas": []}, ""
    espera_subtitulo = False
    ultimo_art = 0
    for cruda in cuerpo.splitlines():
        linea = limpiar_linea(cruda)
        if not linea or RE_DISTRIBUCION.match(cruda):
            continue
        m = RE_ARTICULO.match(cruda)
        if RE_TITULO.match(cruda):
            titulo_vigente, espera_subtitulo = linea, bool(re.fullmatch(r"TÍTULO\s+[IVXL]+\.?", linea))
        elif espera_subtitulo:
            if not m and len(linea.split()) <= 12:   # "De las Definiciones Generales"
                titulo_vigente = f"{titulo_vigente} {linea}"
            espera_subtitulo = False
        if m:
            out.append(actual)
            n = corregir_numero(int(m.group(1)), ultimo_art)
            ultimo_art = n
            etiqueta = f"Artículo {n}"
            if titulo_vigente:
                etiqueta = f"{titulo_vigente} — {etiqueta}"
            actual = {"etiqueta": etiqueta, "lineas": []}
        actual["lineas"].append(linea)
    out.append(actual)
    return [s for s in out if s["lineas"]]
 
 
def _unir_etiquetas(a: str, b: str) -> str:
    """'TÍTULO V — Artículo 18' + 'TÍTULO V — Artículo 19' -> 'TÍTULO V — Artículos 18 y 19'."""
    pa, pb = a.rsplit(" — ", 1), b.rsplit(" — ", 1)
    if len(pa) == 2 and len(pb) == 2 and pa[0] == pb[0]:
        arts = pa[1].replace("Artículos ", "").replace("Artículo ", "").replace(" y ", ", ")
        return f"{pa[0]} — Artículos {arts} y {pb[1].replace('Artículo ', '')}"
    return f"{a} / {b}"
 
 
def fusionar_chicas(secs: list[dict]) -> list[dict]:
    res: list[dict] = []
    pendiente = None
    for s in secs:
        if pendiente:
            s = {"etiqueta": _unir_etiquetas(pendiente["etiqueta"], s["etiqueta"]),
                 "lineas": pendiente["lineas"] + s["lineas"]}
            pendiente = None
        if len(" ".join(s["lineas"]).split()) < MIN_PALABRAS:
            pendiente = s
        else:
            res.append(s)
    if pendiente:
        if res:
            res[-1]["etiqueta"] = _unir_etiquetas(res[-1]["etiqueta"], pendiente["etiqueta"])
            res[-1]["lineas"] += pendiente["lineas"]
        else:
            res.append(pendiente)
    return res
 
 
def partir_largas(palabras: list[str]) -> list[list[str]]:
    if len(palabras) <= MAX_PALABRAS:
        return [palabras]
    paso = MAX_PALABRAS - SOLAPE_PALABRAS
    return [palabras[i:i + MAX_PALABRAS] for i in range(0, len(palabras) - SOLAPE_PALABRAS, paso)]
 
 
def cortar_documento(ruta: Path, base: Path | None = None) -> list[dict]:
    meta, cuerpo = leer_frontmatter(ruta.read_text(encoding="utf-8").replace("\r\n", "\n"))
    cuerpo = normalizar(cuerpo)
    titulo = meta.get("titulo", ruta.stem)
    cabecera_doc = f"{titulo} ({meta.get('tipo_documento', '')}, {meta.get('año', '')})"
 
    rel = str(ruta.relative_to(base)) if base else ruta.name
    chunks = []
    for s in fusionar_chicas(secciones(cuerpo)):
        for j, trozo in enumerate(partir_largas(" ".join(s["lineas"]).split())):
            texto = " ".join(trozo)
            chunks.append({
                "id": f"{rel}#{len(chunks)}",   # único aunque el nombre se repita entre años
                "documento": ruta.name,          # llave hacia la BD (nombre de archivo)
                "ruta": rel,                     # desambigua nombres repetidos entre años
                "titulo": titulo,
                "anio": meta.get("año", ""),
                "tipo": meta.get("tipo_documento", ""),
                "seccion": s["etiqueta"] + (f" (parte {j + 1})" if j else ""),
                "texto": texto,                  # fragmento original (reservado para uso futuro)
                # lo que se embebe: contexto del documento + sección + texto
                "texto_embed": f"{cabecera_doc} — {s['etiqueta']}\n{texto}",
            })
    return chunks
 
 
# ----------------------------------------------------------------- embeddings + LanceDB
def embeber(textos: list[str]) -> list[list[float]]:
    import httpx
    vecs: list[list[float]] = []
    for i in range(0, len(textos), LOTE):
        r = httpx.post(OLLAMA, json={"model": MODELO, "input": textos[i:i + LOTE]}, timeout=600)
        r.raise_for_status()
        vecs += r.json()["embeddings"]
        print(f"  embebidos {min(i + LOTE, len(textos))}/{len(textos)}")
    return vecs
 
 
def reportar_huecos(chunks: list[dict]) -> None:
    """Avisa documentos con saltos en la numeración de artículos (posible corte fallido u OCR)."""
    from collections import defaultdict
    nums: dict[str, set[int]] = defaultdict(set)
    for c in chunks:
        for grupo in re.findall(r"Art[íi]culos? ([\d y,]+)", c["seccion"]):
            nums[c["documento"]] |= {int(x) for x in re.findall(r"\d+", grupo)}
    sin_art = {c["documento"] for c in chunks} - set(nums)
    huecos = {d: [i for i in range(1, max(v) + 1) if i not in v] for d, v in nums.items()}
    huecos = {d: h for d, h in huecos.items() if h}
    print(f"\nDocumentos sin artículos detectados: {len(sin_art)}")
    for d in sorted(sin_art):
        print(f"  - {d}")
    print(f"Documentos con saltos en la numeración: {len(huecos)}")
    for d, h in sorted(huecos.items()):
        print(f"  - {d}: faltan {h}")
 
 
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("carpeta", help="carpeta con los .md (p. ej. input)")
    ap.add_argument("--db", default="lancedb_buscador", help="carpeta LanceDB de salida")
    ap.add_argument("--solo-cortar", action="store_true", help="no embebe; escribe chunks_revision.jsonl")
    args = ap.parse_args()
 
    archivos = sorted(Path(args.carpeta).rglob("*.md"))   # incluye subcarpetas por año
    nombres = [f.name for f in archivos]
    repetidos = {n for n in nombres if nombres.count(n) > 1}
    if repetidos:
        print(f"OJO: {len(repetidos)} nombres de archivo repetidos entre carpetas: {sorted(repetidos)[:10]}")
    chunks = [c for f in archivos for c in cortar_documento(f, Path(args.carpeta))]
    largos = [len(c["texto"].split()) for c in chunks]
    print(f"{len(archivos)} documentos -> {len(chunks)} chunks "
          f"(palabras: min {min(largos)}, prom {sum(largos) // len(largos)}, max {max(largos)})")
 
    if args.solo_cortar:
        with open("chunks_revision.jsonl", "w", encoding="utf-8") as fh:
            for c in chunks:
                fh.write(json.dumps(c, ensure_ascii=False) + "\n")
        print("Revisión escrita en chunks_revision.jsonl")
        reportar_huecos(chunks)
        return
 
    import lancedb
    vecs = embeber([c["texto_embed"] for c in chunks])
    for c, v in zip(chunks, vecs):
        c["vector"] = v
    lancedb.connect(args.db).create_table("chunks", data=chunks, mode="overwrite")
    print(f"Tabla 'chunks' guardada en {args.db}/ ({len(chunks)} filas, dim {len(vecs[0])})")
 
 
if __name__ == "__main__":
    main()
 