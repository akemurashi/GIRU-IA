"""Troceo por documento para GRAIL v0.1.7 (GIRU-IA).

El problema
-----------
El cargador de GRAIL (`grail/indexing/loader.py`, `FileLoader.build_text_units`)
concatena TODOS los documentos en un solo texto, separados por
`---DOCUMENT_BOUNDARY---`, y recién después lo corta en trozos de 2000 tokens.
Así, un trozo puede contener el final de un decreto y el comienzo del siguiente,
y los trozos del medio no dicen a qué decreto pertenecen. En el grafo
GIRU_IA_72b (run 2026-10-01T10-36-34-73d30) eso afectó a 304 de 1125 trozos
(27 %), y 207 de los 383 documentos nunca tuvieron un trozo propio.

La solución
-----------
Se reemplaza en memoria `FileLoader.build_text_units` por una versión que llama
al método ORIGINAL una vez por archivo. Como cada llamada recibe un solo
documento, ningún trozo puede cruzar una frontera. Se reutiliza el código de
GRAIL tal cual (lectura, frontmatter, provenance, mapping.json); solo cambia el
orden de las operaciones. No se modifica ni la librería ni la carpeta input/.

Opcionalmente (activado por defecto en `indexar.py`) cada trozo empieza con el
marcador que el prompt `entity_relation.py` v3 ya espera y que nunca había
llegado al modelo:

    [DOCUMENTO: DECRETO 383/2023 | 383.2023 DECRETO - Promulga ROAS]

El identificador se deduce del nombre del archivo y de la carpeta de año. Si no
se puede deducir con seguridad, el marcador lleva solo el nombre del archivo.
Se puede corregir a mano con un CSV `archivo;identificador;carpeta` (ver `indexar.py`).
El tamaño de cada trozo se reduce en lo que pesa el marcador, de modo que
marcador + texto nunca supera `chunk_size`.

Compatibilidad
--------------
- Verificado contra GRAIL v0.1.7. Si cambia la firma de `build_text_units`,
  `activar()` se niega a parchear y lo dice.
- `append_files` (reindexación incremental) y `memory/project.py` llaman a
  `build_text_units`, así que también quedan troceados por documento.
- `batch_edit_documents` agrupa por los documentos de cada trozo; como ahora
  cada trozo tiene uno solo, también re-trocea por documento.
"""
from __future__ import annotations

import csv
import inspect
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("giru.troceo")

_ORIGINAL = None
_CFG: dict[str, Any] = {"encabezado": False, "identificadores": {}}


# ---------------------------------------------------------------------------
# Identificador del documento a partir del nombre del archivo
# ---------------------------------------------------------------------------
_PATRONES = [
    # 383.2023 DECRETO ... | 039.1998 DECRETO | DECRETO 060.2010 | 016.D.1981 DECRETO
    # DECRETO 002.99 ...
    re.compile(r"^(?:DECRETO\s+)?(\d{1,3})\.(?:D\.)?(\d{4})\b", re.I),
    re.compile(r"^DECRETO\s+(\d{1,3})\.(\d{2})\b", re.I),
    # 034.97 DECRETO | 025.D.81 DECRETO
    re.compile(r"^(\d{1,3})\.(?:D\.)?(\d{2})\s+DECRETO", re.I),
    # DECRER032.06 | DECRER010.2009
    re.compile(r"^DECRER\s*(\d{1,3})\.(\d{2,4})\b", re.I),
    # DEC.REC_21-D-89 | DEC.REC_47-95 | DEC.REC_2_90 | DEC.REC_28.94 | DEC.REC.005.2007
    re.compile(r"^DEC\.?\s*REC[_\s.]*(\d{1,3})[-_.](?:D-)?(\d{2,4})\b", re.I),
    # Decreto_30-D-89 | Decreto_05-91 | Decreto-032-03
    re.compile(r"^Decreto[_\s-]*(\d{1,3})-(?:D-?)?(\d{2,4})\b", re.I),
    # D.R.41.91 | D.R. 445/2021 | DR 20-D-87
    re.compile(r"^D\.?\s*R\.?\s*N?[°º]?\s*(\d{1,3})[./-](?:D-)?(\d{2,4})\b", re.I),
    # Reglamento_Esfuerzo_Progreso(32-03) | Reglamento_General_2(131-D-80): el
    # reglamento promulgado por ese decreto
    re.compile(r"\((\d{1,3})-(?:D-)?(\d{2})\)"),
]
# Series que NO son decretos de Rectoría: se dejan sin identificador para no
# fabricar colisiones de numeración (DECRETO CS del Presidente del Consejo Superior).
_SERIES_EXCLUIDAS = re.compile(r"Presidente\s+de\s+CS|\bDECRETO\s+CS\b", re.I)


def identificador(ruta: str) -> Optional[str]:
    """'input/1989/Decreto_30-D-89.md' -> 'DECRETO 030/1989'. None si no es seguro.

    Año de 4 dígitos en el nombre: se confía en el nombre. Año de 2 dígitos: se
    acepta solo si coincide con la carpeta de año (verificación independiente).
    """
    p = Path(str(ruta).replace("\\", "/"))
    nombre = p.stem
    if _SERIES_EXCLUIDAS.search(nombre):
        return None
    anio_carpeta = None
    for parte in p.parts:
        if re.fullmatch(r"(19|20)\d{2}", parte):
            anio_carpeta = int(parte)
    for pat in _PATRONES:
        m = pat.search(nombre)
        if not m:
            continue
        num, a = int(m.group(1)), m.group(2)
        if len(a) == 4:
            anio = int(a)
        elif len(a) == 2:
            anio = 1900 + int(a) if int(a) >= 70 else 2000 + int(a)
            if anio_carpeta is not None and anio != anio_carpeta:
                return None
        else:
            return None
        if not (1970 <= anio <= 2030) or num == 0:
            return None
        return f"DECRETO {num:03d}/{anio}"
    return None


def _normalizar(s: str) -> str:
    return unicodedata.normalize("NFC", s).strip()


def cargar_identificadores(ruta_csv: Optional[str | Path]) -> dict[str, str]:
    """CSV con columnas `archivo;identificador[;carpeta]` (separador ; o ,).

    - `archivo`: nombre del .md (sin carpeta).
    - `carpeta` (opcional): carpeta de año; sirve cuando dos años tienen un
      archivo con el mismo nombre.
    - `identificador`: vacío = usar el deducido del nombre (si lo hay);
      `-` = forzar marcador sin identificador; otro valor = usar ese.
    """
    if not ruta_csv:
        return {}
    ruta_csv = Path(ruta_csv)
    if not ruta_csv.exists():
        raise FileNotFoundError(f"No existe el CSV de identificadores: {ruta_csv}")
    texto = ruta_csv.read_text(encoding="utf-8-sig")
    sep = ";" if texto.count(";") >= texto.count(",") else ","
    out: dict[str, str] = {}
    for fila in csv.DictReader(texto.splitlines(), delimiter=sep):
        archivo = _normalizar(fila.get("archivo", "") or "")
        ident = _normalizar(fila.get("identificador", "") or "")
        carpeta = _normalizar(fila.get("carpeta", "") or "")
        if archivo and ident:
            out[f"{carpeta}/{archivo}" if carpeta else archivo] = ident
    return out


def identificador_final(ruta: str) -> Optional[str]:
    """Identificador manual (CSV) si existe; si no, el deducido del nombre."""
    p = Path(str(ruta).replace("\\", "/"))
    archivo, carpeta = _normalizar(p.name), _normalizar(p.parent.name)
    manual = _CFG["identificadores"]
    valor = manual.get(f"{carpeta}/{archivo}", manual.get(archivo))
    if valor == "-":
        return None
    return valor or identificador(ruta)


def marcador(ruta: str, titulo: str = "") -> str:
    nombre = Path(_normalizar(Path(str(ruta).replace("\\", "/")).name)).stem
    ident = identificador_final(ruta)
    return f"[DOCUMENTO: {ident} | {nombre}]" if ident else f"[DOCUMENTO: {nombre}]"


# ---------------------------------------------------------------------------
# Parche
# ---------------------------------------------------------------------------
def _build_text_units_por_documento(self, keys: Optional[list[str]] = None):
    import pandas as pd
    from grail.utils.chunker import TokenTextSplitter

    keys = keys if keys is not None else self.find()
    if not keys:
        return pd.DataFrame(), pd.DataFrame(), {}

    splitter_original = self._splitter
    frontera_original = self.document_boundary
    docs, tus, mapping = [], [], {}
    try:
        # Sin separador: con un solo documento por llamada solo quedaría colgando
        # al final del último trozo.
        self.document_boundary = ""
        for key in keys:
            enc = ""
            if _CFG["encabezado"]:
                enc = marcador(key, Path(key).name) + "\n\n"
                n_enc = splitter_original.count_tokens(enc)
                tam = max(splitter_original.chunk_size - n_enc,
                          splitter_original.chunk_overlap + 1)
                self._splitter = TokenTextSplitter(
                    chunk_size=tam,
                    chunk_overlap=splitter_original.chunk_overlap,
                    encoding_name=splitter_original.encoding_name,
                )
            d, t, m = _ORIGINAL(self, keys=[key])
            if d.empty:
                continue
            if enc and not t.empty:
                t = t.copy()
                t["text"] = enc + t["text"]
                t["n_tokens"] = t["text"].map(splitter_original.count_tokens)
            docs.append(d)
            tus.append(t)
            mapping.update(m)
    finally:
        self._splitter = splitter_original
        self.document_boundary = frontera_original

    if not docs:
        self.reporter.warning("No files were successfully read.")
        return pd.DataFrame(), pd.DataFrame(), {}

    docs_df = pd.concat(docs, ignore_index=True)
    tus_df = pd.concat(tus, ignore_index=True) if tus else pd.DataFrame()
    self.reporter.info(
        f"[GIRU] Troceo por documento: {len(docs_df)} documentos -> "
        f"{len(tus_df)} trozos, ninguno cruza documentos"
        + (" (con marcador [DOCUMENTO: ...])" if _CFG["encabezado"] else "")
    )
    return docs_df, tus_df, mapping


def activar(encabezado: bool = True,
            identificadores_csv: Optional[str | Path] = None) -> None:
    """Reemplaza FileLoader.build_text_units. Idempotente."""
    global _ORIGINAL
    from grail.indexing.loader import FileLoader

    _CFG["encabezado"] = encabezado
    _CFG["identificadores"] = cargar_identificadores(identificadores_csv)

    actual = FileLoader.build_text_units
    if getattr(actual, "_giru_troceo", False):
        return
    params = list(inspect.signature(actual).parameters)
    if params != ["self", "keys"]:
        raise RuntimeError(
            "giru_troceo: la firma de FileLoader.build_text_units cambió "
            f"({params}); revisar el parche antes de indexar.")
    _ORIGINAL = actual
    _build_text_units_por_documento._giru_troceo = True  # type: ignore[attr-defined]
    FileLoader.build_text_units = _build_text_units_por_documento
    log.info("giru_troceo activo (encabezado=%s, ids manuales=%d)",
             encabezado, len(_CFG["identificadores"]))


def desactivar() -> None:
    from grail.indexing.loader import FileLoader
    if _ORIGINAL is not None:
        FileLoader.build_text_units = _ORIGINAL
