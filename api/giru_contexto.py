"""giru_contexto.py — Opción B: cascade redacta con los chunks por artículo del buscador.

El problema (medido el 03-11-2026, 141 preguntas)
-------------------------------------------------
En el 42% de las preguntas el documento correcto NUNCA llega al contexto del modelo.
Causas, todas en los fragmentos de texto de GRAIL:

  - son de 2.000 tokens y el loader concatena todo el corpus antes de cortar:
    27% de los fragmentos mezcla 2 a 4 decretos y 207 de 383 documentos no tienen
    ningún fragmento propio;
  - el modelo los ve como <source id="uuid">, sin nombre de documento ni artículo;
  - caben ~6 por consulta.

El índice del buscador (dev\\buscador, ~7.700 chunks por artículo, un solo documento
por chunk) recupera mejor: solo con BM25 pone el reglamento correcto primero en el
63% de las preguntas, contra 50% del sistema actual.

Qué hace
--------
Reemplaza, SOLO en cascade, el bloque de fragmentos que arma GRAIL
(build_text_unit_context) por chunks del índice del buscador:

  1. Antes de la búsqueda se puntúan los ~7.700 chunks contra la consulta (coseno con
     bge-m3 + BM25, la misma fórmula que /buscar).
  2. Los documentos que el GRAFO trajo (los fragmentos de GRAIL mejor rankeados por
     cascade) reciben un bono: la señal del grafo se conserva, pero ya no decide sola.
  3. Se llenan los tokens del presupuesto con los mejores chunks, con tope por
     documento (para que entren varios documentos) y sin repetir textos idénticos
     (duplicados y versiones del corpus).
  4. Cada chunk va con su nombre de archivo, sección/artículo y año:

        <source id="3" documento="050.97 DECRETO - ....md" seccion="TÍTULO TERCERO —
        Artículo 14" anio="1997">texto del artículo</source>

Las entidades, las relaciones y los reportes de comunidad del grafo NO cambian.
`context_data["sources"]` mantiene sus columnas (text, document_id, document_ids con
el id de GRAIL), así que giru_citas.py y el ranking de fuentes siguen funcionando igual.

    GIRU_CONTEXTO_CHUNKS=1     activar (por defecto 0 = fragmentos de GRAIL)
    GIRU_CHUNKS_POR_DOC=4      tope de chunks por documento
    GIRU_BONO_GRAFO=0.15       bono para documentos que trajo el grafo
    GIRU_DOCS_GRAFO=8          cuántos fragmentos de GRAIL (los mejores) dan el bono

Paso 4 (03-11): preferir la versión vigente
-------------------------------------------
El corpus tiene muchas versiones del mismo reglamento (ROAS: 11, RIOHS: 10) y el error
real más frecuente tras la opción B fue elegir una norma antigua habiendo una vigente.

    GIRU_PREFERIR_VIGENTE=1    activar (por defecto 0)
    GIRU_PENA_ANTIGUA=0.10     resta a un documento que tiene una versión POSTERIOR
    GIRU_PENA_DEROGADA=0.10    resta extra si además está marcado como derogado

Cómo, sin perder citas que deben ser a normas antiguas:
  - Solo resta puntaje: la versión antigua sigue entrando al contexto si es relevante
    (el tope por documento deja lugar a varias versiones) y puede salir en las fuentes.
  - "Versión posterior" = mismo grupo de contenido (familias_versiones.json, >=60% de
    texto compartido) Y nombre de archivo parecido Y año mayor. El doble criterio evita
    tratar como versiones a decretos que solo comparten la plantilla (nombramientos).
  - Derogado = nombre de archivo con "derogado"/"NoVigente"/"NV", o estado DEROGADO en
    GIRU_ESTADOS (estado_documentos.json), si se entrega. Solo resta si el documento
    TAMBIÉN tiene una versión posterior en el corpus: si su reemplazo no está, sigue
    siendo la mejor fuente disponible (caso ROS 375/2015).
  - NO se aplica si la pregunta nombra un decreto o un año ("032/2006", "1994") o pide
    lo antiguo ("anterior", "original", "derogado", "histórico"...).
  - Cada fragmento lleva estado="derogado" cuando corresponde, para que el modelo pueda
    citar una norma antigua y aclarar que no está vigente.

No toca el contrato de la API.
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

log = logging.getLogger("giru.contexto")

ACTIVADO = os.getenv("GIRU_CONTEXTO_CHUNKS", "0") == "1"
CHUNKS_POR_DOC = int(os.getenv("GIRU_CHUNKS_POR_DOC", "4"))
BONO_GRAFO = float(os.getenv("GIRU_BONO_GRAFO", "0.15"))
DOCS_GRAFO = int(os.getenv("GIRU_DOCS_GRAFO", "8"))
PREFERIR_VIGENTE = os.getenv("GIRU_PREFERIR_VIGENTE", "0") == "1"
PENA_ANTIGUA = float(os.getenv("GIRU_PENA_ANTIGUA", "0.10"))
PENA_DEROGADA = float(os.getenv("GIRU_PENA_DEROGADA", "0.10"))
FAMILIAS_RUTA = Path(os.getenv("GIRU_FAMILIAS",
                               Path(__file__).resolve().parent / "familias_versiones.json"))

# La pregunta pide una norma concreta o lo antiguo: no se toca el orden.
RE_PIDE_HISTORICO = re.compile(
    r"\b\d{1,4}\s*[/.-]\s*\d{2,4}\b|\b(19|20)\d{2}\b|\bn[°ºo]\.?\s*\d+|"
    r"antigu|anterior|original|histor|derogad|primer[ao]? versi|version previa|"
    r"antes de (la|el) (modificaci|reforma)|ya no (rige|esta vigente)", re.I)

# Puntajes de la consulta en curso. ContextVar y no global: cada consulta concurrente
# (asyncio) ve los suyos.
_puntajes: contextvars.ContextVar[Optional[np.ndarray]] = contextvars.ContextVar(
    "giru_puntajes_chunks", default=None)

_cfg: dict[str, Any] = {}
_activado = False


def _basename(ruta: Any) -> str:
    return str(ruta).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def _ruta_relativa(path: Any) -> str:
    """'input/1997/x.md' -> '1997/x.md' (misma forma que la columna `ruta` del buscador)."""
    p = str(path).replace("\\", "/")
    return p.split("input/", 1)[1] if "input/" in p else p


def _mapa_documentos(documents: pd.DataFrame) -> tuple[dict[str, str], dict[str, str]]:
    """(ruta relativa -> id GRAIL, nombre de archivo -> id GRAIL)."""
    por_ruta, por_nombre = {}, {}
    if documents is None or documents.empty:
        return por_ruta, por_nombre
    for fila in documents.itertuples():
        path = getattr(fila, "path", "") or getattr(fila, "title", "")
        por_ruta.setdefault(_ruta_relativa(path), fila.id)
        por_nombre.setdefault(_basename(path), fila.id)
    return por_ruta, por_nombre


# ---------------------------------------------------------------------------
# 1. Antes de buscar: puntuar los chunks contra la consulta
# ---------------------------------------------------------------------------
async def _embeber(texto: str) -> np.ndarray:
    import httpx

    async with httpx.AsyncClient(timeout=60) as cli:
        r = await cli.post(f"{_cfg['ollama']}/api/embed",
                           json={"model": _cfg["modelo_emb"], "input": [texto]})
        r.raise_for_status()
        v = np.asarray(r.json()["embeddings"][0], dtype=np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def _indice():
    import giru_atribucion

    return giru_atribucion.indice(_cfg["buscador_dir"], _cfg["proyecto"])


_VACIAS = {"decreto", "dr", "dec", "rec", "regl", "reglamento", "promulga", "md", "de",
           "del", "la", "el", "los", "las", "y", "en", "vf", "modif", "d", "n", "texto",
           "actualizado", "refundido", "nuevo", "version", "corregida", "completo"}


def _palabras(nombre: str) -> set[str]:
    t = unicodedata.normalize("NFD", nombre.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return {w for w in re.findall(r"[a-z]{3,}", t) if w not in _VACIAS}


def _nombres_parecidos(a: str, b: str) -> bool:
    pa, pb = _palabras(a), _palabras(b)
    return bool(pa and pb) and len(pa & pb) / min(len(pa), len(pb)) >= 0.5


_pena: Optional[np.ndarray] = None
_derogado_doc: dict[str, bool] = {}


def _penalizacion() -> np.ndarray:
    """Resta por chunk (0 si no corresponde). Se calcula una vez por proceso."""
    global _pena
    if _pena is not None:
        return _pena
    idx = _indice()
    familias: dict[str, int] = {}
    try:
        for i, grupo in enumerate(json.loads(FAMILIAS_RUTA.read_text(encoding="utf-8"))):
            for nombre in grupo:
                familias[nombre] = i
    except (OSError, ValueError):
        log.warning("GIRU: sin familias de versiones (%s); solo se usa 'derogado'", FAMILIAS_RUTA)

    anio_doc: dict[str, int] = {}
    for i, d in enumerate(idx.documento):
        anio_doc[d] = max(anio_doc.get(d, 0), idx.anio[i] or 0)
        _derogado_doc[d] = _derogado_doc.get(d, False) or idx.derogado(i)

    miembros: dict[int, list[str]] = {}
    for d, f in familias.items():
        if d in anio_doc:
            miembros.setdefault(f, []).append(d)

    pena_doc: dict[str, float] = {}
    reemplazados = 0
    for d in anio_doc:
        p = 0.0
        f = familias.get(d)
        if f is not None and any(
                otro != d and anio_doc[otro] > anio_doc[d] and _nombres_parecidos(d, otro)
                for otro in miembros.get(f, [])):
            p += PENA_ANTIGUA
            reemplazados += 1
            # Derogado solo resta si su reemplazo ESTA en el corpus. Si no (ROS 2015,
            # derogado por un decreto que no tenemos), sigue siendo la mejor fuente.
            if _derogado_doc[d]:
                p += PENA_DEROGADA
        pena_doc[d] = p
    _pena = np.fromiter((pena_doc[d] for d in idx.documento), dtype=np.float32)
    log.info("GIRU: preferir vigente -> %d documentos con versión posterior, %d derogados",
             reemplazados, sum(_derogado_doc.values()))
    return _pena


def _envolver_asearch(clase) -> None:
    original = clase.asearch

    async def asearch(self, query, *args, **kwargs):
        import asyncio

        token = None
        try:
            idx = await asyncio.to_thread(_indice)
            historial = kwargs.get("conversation_history")
            consulta_emb = self._enrich_query(query, historial)   # igual que cascade
            vec = await _embeber(consulta_emb)
            s = await asyncio.to_thread(idx.puntuar, query, vec, set())
            if PREFERIR_VIGENTE and not RE_PIDE_HISTORICO.search(
                    str(query).split("[[GIRU_EXPANSION]]", 1)[0]):
                s = s - await asyncio.to_thread(_penalizacion)
            token = _puntajes.set(s)
        except Exception:                                            # noqa: BLE001
            log.exception("GIRU: no se pudieron puntuar los chunks; se usan los de GRAIL")
        try:
            return await original(self, query, *args, **kwargs)
        finally:
            if token is not None:
                _puntajes.reset(token)

    asearch._giru_original = original                # type: ignore[attr-defined]
    clase.asearch = asearch


# ---------------------------------------------------------------------------
# 2. Al armar el contexto: chunks del buscador en vez de fragmentos de GRAIL
# ---------------------------------------------------------------------------
def _construir(text_units, entity_names, *, max_tokens=3000, documents=None, mapping=None,
               _original=None):
    from grail.query.retrieval import tiktoken_len

    puntajes = _puntajes.get()
    if puntajes is None:                       # no se pudo puntuar: comportamiento de GRAIL
        return _original(text_units, entity_names, max_tokens=max_tokens,
                         documents=documents, mapping=mapping)

    idx = _indice()
    por_ruta, por_nombre = _mapa_documentos(documents)
    id_a_nombre = {v: k for k, v in por_nombre.items()}

    # Señal del grafo: documentos de los mejores fragmentos de GRAIL (ya vienen
    # ordenados por la puntuación de cascade).
    docs_grafo: set[str] = set()
    if text_units is not None and not text_units.empty:
        for _, fila in text_units.head(DOCS_GRAFO).iterrows():
            crudo = fila.get("document_ids")
            ids = list(crudo) if crudo is not None and len(crudo) else [fila.get("document_id")]
            docs_grafo.update(id_a_nombre.get(d, "") for d in ids if d)
    s = puntajes
    if docs_grafo and BONO_GRAFO:
        bono = np.fromiter((d in docs_grafo for d in idx.documento), dtype=bool)
        s = s + BONO_GRAFO * bono

    cabecera, pie = "<sources>", "</sources>"
    usado = tiktoken_len(cabecera) + tiktoken_len(pie)
    lineas, filas = [], []
    por_doc: dict[str, int] = {}
    vistos: set[str] = set()
    for i in np.argsort(-s):
        i = int(i)
        doc = idx.documento[i]
        if por_doc.get(doc, 0) >= CHUNKS_POR_DOC:
            continue
        huella = idx.texto[i][:300].lower()
        if huella in vistos:                   # mismo texto en otra versión/duplicado
            continue
        gid = por_ruta.get(idx.ruta[i]) or por_nombre.get(doc)
        n = len(lineas) + 1
        atributos = f'id="{n}" documento="{doc.replace(chr(34), chr(39))}"'
        if idx.seccion[i]:
            atributos += f' seccion="{idx.seccion[i].replace(chr(34), chr(39))}"'
        if idx.anio[i]:
            atributos += f' anio="{idx.anio[i]}"'
        if idx.derogado(i):
            atributos += ' estado="derogado"'
        texto = idx.texto[i].replace("\n", " ")
        linea = f"<source {atributos}>\n{texto}\n</source>"
        tok = tiktoken_len(linea)
        if usado + tok > max_tokens:
            if usado > max_tokens * 0.9:
                break
            continue                           # este no cabe; puede caber uno más corto
        vistos.add(huella)
        por_doc[doc] = por_doc.get(doc, 0) + 1
        lineas.append(linea)
        usado += tok
        filas.append({
            "id": f"chunk:{i}",
            "text": idx.texto[i],
            "document_id": gid,
            "document_ids": [gid] if gid else [],
            "seccion": idx.seccion[i],
            "documento": doc,
        })

    log.info("GIRU: contexto con %d chunks del buscador de %d documentos (%d tokens)",
             len(filas), len(por_doc), usado)
    return "\n".join([cabecera, *lineas, pie]), pd.DataFrame(filas)


# ---------------------------------------------------------------------------
def activar(*, buscador_dir: Path, proyecto: Path, ollama: str, modelo_emb: str) -> None:
    """Idempotente. Debe correr DESPUÉS de giru_recuperacion.activar()."""
    global _activado
    if _activado or not ACTIVADO:
        return
    import grail.query.cascade_search as cs

    _cfg.update(buscador_dir=Path(buscador_dir), proyecto=Path(proyecto),
                ollama=ollama, modelo_emb=modelo_emb)

    clase = getattr(cs.CascadeSearch, "_giru_original", cs.CascadeSearch)
    _envolver_asearch(clase)

    original = cs.build_text_unit_context

    def construir(text_units, entity_names, **kw):
        return _construir(text_units, entity_names, _original=original, **kw)

    cs.build_text_unit_context = construir
    _activado = True
    log.info("GIRU: cascade usa los chunks del buscador (tope %d por documento, bono grafo %.2f)",
             CHUNKS_POR_DOC, BONO_GRAFO)


def estado() -> dict:
    return {"activado": _activado, "chunks_por_doc": CHUNKS_POR_DOC,
            "bono_grafo": BONO_GRAFO, "docs_grafo": DOCS_GRAFO,
            "preferir_vigente": PREFERIR_VIGENTE, "pena_antigua": PENA_ANTIGUA,
            "pena_derogada": PENA_DEROGADA}
