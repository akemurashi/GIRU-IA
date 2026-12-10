"""Lanzador de GRAIL con troceo por documento (GIRU-IA).

Reemplaza a `python -m grail.cli.main ...`: acepta los mismos subcomandos y
argumentos, pero antes activa `giru_troceo` para que ningún trozo mezcle dos
documentos y cada trozo empiece con su marcador [DOCUMENTO: ...].

Uso (parado en la carpeta del proyecto GRAIL, la que tiene grail.yaml e input/):

    python <repo>/indexacion/indexar.py --revisar .      # solo trocea y reporta (sin LLM, minutos)
    python <repo>/indexacion/indexar.py index .          # indexación completa
    python <repo>/indexacion/indexar.py status .         # cualquier otro subcomando de GRAIL

Además activa `giru_dedup` (corrección en memoria de la fusión de entidades
duplicadas de GRAIL; reemplaza a parche_dedup.py).

Opciones propias (se quitan antes de pasarle el resto a GRAIL):
    --sin-parche-dedup    no activar giru_dedup
    --sin-marcador        trocea por documento pero sin la línea [DOCUMENTO: ...]
    --ids ARCHIVO.csv     identificadores manuales (archivo;identificador;carpeta). Por
                          defecto se usa <proyecto>/identificadores.csv si existe.
    --revisar [CARPETA]   no indexa: escribe troceo_revision.csv y compara con el
                          troceo original de GRAIL.

También por variable de entorno: GIRU_TROCEO_MARCADOR=0 equivale a --sin-marcador.

En Windows con App Control: este archivo registra, igual que run_api.py, un
sustituto de plistlib SOLO si el real no se puede importar (cadena
graspologic -> matplotlib -> plistlib -> pyexpat, que Leiden necesita al indexar).
"""
from __future__ import annotations

import os
import sys
import types
from pathlib import Path

AQUI = Path(__file__).resolve().parent
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))


# ----------------------------------------------------------- compatibilidad
def _stub(nombre: str, **atributos) -> None:
    if nombre in sys.modules:
        return
    try:
        __import__(nombre)
        return
    except ImportError:
        pass
    m = types.ModuleType(nombre)
    for k, v in atributos.items():
        setattr(m, k, v)
    sys.modules[nombre] = m
    print(f"[compat] {nombre} bloqueado: se usa un sustituto vacío")


def _preparar_entorno() -> None:
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("PYTHONUTF8", "1")
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    def _no(*_a, **_k):
        raise RuntimeError("plistlib no disponible en este entorno")

    _stub("plistlib", load=_no, loads=_no, dump=_no, dumps=_no, FMT_XML=1, FMT_BINARY=2)


# ----------------------------------------------------------------- argumentos
def _extraer_opciones(argv: list[str]) -> tuple[dict, list[str]]:
    op = {"marcador": os.getenv("GIRU_TROCEO_MARCADOR", "1") != "0",
          "ids": None, "revisar": None, "dedup": True}
    resto: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--sin-marcador":
            op["marcador"] = False
        elif a == "--sin-parche-dedup":
            op["dedup"] = False
        elif a == "--ids":
            op["ids"] = argv[i + 1]
            i += 1
        elif a == "--revisar":
            siguiente = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("-") else "."
            op["revisar"] = siguiente
            if siguiente != ".":
                i += 1
            elif i + 1 < len(argv) and argv[i + 1] == ".":
                i += 1
        else:
            resto.append(a)
        i += 1
    return op, resto


def _carpeta_proyecto(resto: list[str], revisar: str | None) -> Path:
    if revisar:
        return Path(revisar).resolve()
    # primer argumento posicional después del subcomando (index . / status .)
    pos = [a for a in resto if not a.startswith("-")]
    return Path(pos[1]).resolve() if len(pos) >= 2 else Path(".").resolve()


# ------------------------------------------------------------------- revisar
def revisar(proyecto: Path, marcador: bool, ids_csv) -> int:
    import csv

    from grail.config import load_config
    from grail.indexing.loader import FileLoader
    from grail.storage import LocalStorage

    import giru_troceo

    cfg = load_config(proyecto)
    idx = cfg.indexing

    def nuevo_loader() -> FileLoader:
        return FileLoader(storage=LocalStorage(proyecto), input_folder=idx.input_folder,
                          output_folder="output", chunk_size=idx.chunk_size,
                          chunk_overlap=idx.chunk_overlap, encoding_name=idx.encoding_name,
                          document_boundary=idx.document_boundary)

    print(f"Proyecto: {proyecto}")
    print(f"chunk_size={idx.chunk_size}  chunk_overlap={idx.chunk_overlap}  encoding={idx.encoding_name}")

    # 1) troceo ORIGINAL de GRAIL, para comparar
    giru_troceo.desactivar()
    l0 = nuevo_loader()
    keys = l0.find()
    d0, t0, _ = l0.build_text_units(keys=keys)
    cruzan0 = int((t0["document_ids"].apply(len) > 1).sum())
    propios0 = {i for ids in t0["document_ids"] if len(ids) == 1 for i in ids}

    # 2) troceo POR DOCUMENTO
    giru_troceo.activar(encabezado=marcador, identificadores_csv=ids_csv)
    l1 = nuevo_loader()
    d1, t1, _ = l1.build_text_units(keys=keys)
    cruzan1 = int((t1["document_ids"].apply(len) > 1).sum())

    # 3) exactitud: cada trozo (sin marcador) es texto literal de SU documento
    crudo = dict(zip(d1["id"], d1["raw_content"]))
    no_literal = 0
    for fila in t1.itertuples():
        cuerpo = fila.text.split("\n\n", 1)[1] if marcador else fila.text
        if cuerpo.strip() and cuerpo.strip()[:200] not in crudo[fila.document_id]:
            no_literal += 1

    print("\n                         GRAIL original   por documento")
    print(f"  documentos             {len(d0):>14}   {len(d1):>13}")
    print(f"  trozos                 {len(t0):>14}   {len(t1):>13}")
    print(f"  trozos que cruzan docs {cruzan0:>14}   {cruzan1:>13}")
    print(f"  docs con trozo propio  {len(propios0):>14}   {len(d1):>13}")
    print(f"  tokens máx. por trozo  {int(t0['n_tokens'].max()):>14}   {int(t1['n_tokens'].max()):>13}")
    print(f"  tokens totales         {int(t0['n_tokens'].sum()):>14}   {int(t1['n_tokens'].sum()):>13}")
    print(f"\n  trozos cuyo texto no aparece literal en su documento: {no_literal}")

    # 4) reporte por documento
    salida = proyecto / "troceo_revision.csv"
    por_doc = t1.groupby("document_id").agg(trozos=("id", "count"), tokens=("n_tokens", "sum"))
    with salida.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["archivo", "carpeta", "identificador", "marcador", "trozos", "tokens"])
        sin_id = 0
        for fila in d1.itertuples():
            ruta = str(fila.path)
            ident = giru_troceo.identificador_final(ruta)
            sin_id += not ident
            w.writerow([Path(ruta).name, Path(ruta).parent.name, ident or "",
                        giru_troceo.marcador(ruta, fila.title),
                        int(por_doc.loc[fila.id, "trozos"]), int(por_doc.loc[fila.id, "tokens"])])
    print(f"  documentos sin identificador deducido: {sin_id} (ver columna 'identificador' vacía)")
    print(f"\nReporte: {salida}")
    print("Para corregir o completar identificadores: editar identificadores.csv "
          "(archivo;identificador;carpeta) en la carpeta del proyecto y volver a revisar. "
          "Identificador vacío = el deducido; '-' = sin identificador.")
    ok = cruzan1 == 0 and no_literal == 0
    print("\nRESULTADO:", "OK — ningún trozo mezcla documentos" if ok else "REVISAR")
    return 0 if ok else 1


# ---------------------------------------------------------------------- main
def main() -> int:
    _preparar_entorno()
    op, resto = _extraer_opciones(sys.argv[1:])
    proyecto = _carpeta_proyecto(resto, op["revisar"])
    ids_csv = op["ids"] or (proyecto / "identificadores.csv"
                            if (proyecto / "identificadores.csv").exists() else None)

    if op["revisar"]:
        return revisar(proyecto, op["marcador"], ids_csv)

    import giru_troceo
    giru_troceo.activar(encabezado=op["marcador"], identificadores_csv=ids_csv)
    print(f"[GIRU] troceo por documento ACTIVO (marcador={'sí' if op['marcador'] else 'no'}, "
          f"ids manuales={ids_csv or 'ninguno'})")
    import giru_tokens
    print(f"[GIRU] registro de tokens ACTIVO -> {giru_tokens.activar(proyecto)}")
    if op["dedup"]:
        import giru_dedup
        giru_dedup.activar()
        print("[GIRU] corrección de dedup ACTIVA (giru_dedup)")

    from grail.cli.main import app
    sys.argv = [sys.argv[0]] + resto
    app()
    return 0


if __name__ == "__main__":
    sys.exit(main())
