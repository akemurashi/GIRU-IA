"""
familias_versiones.py — Grupos de versiones del mismo texto en el corpus.

Para qué sirve
--------------
La API (api/giru_contexto.py, con GIRU_PREFERIR_VIGENTE=1) resta puntaje a un
documento cuando existe una versión POSTERIOR del mismo reglamento en el corpus.
Para saber qué documentos son "el mismo reglamento" usa api/familias_versiones.json:
una lista de grupos de nombres de archivo que comparten la mayor parte del texto.
Ese archivo depende del corpus: si se agregan, quitan o renombran documentos, hay
que regenerarlo con este script.

Cómo se calcula
---------------
1. Se quita el frontmatter, se pasa a minúsculas, sin tildes ni signos.
2. Cada documento se convierte en el conjunto de sus secuencias de 5 palabras
   seguidas (shingles).
3. Dos documentos son de la misma familia si la parte común es al menos el 60 %
   del más corto (|A ∩ B| / min(|A|, |B|) >= 0,60). Así, un texto refundido y el
   decreto que lo promulga quedan juntos aunque uno sea mucho más largo.
4. Las parejas se unen transitivamente (si A~B y B~C, A, B y C forman un grupo).
   Se guardan solo los grupos de dos o más documentos.

La API no trata como versiones a dos documentos solo por estar en el mismo grupo:
además exige nombre de archivo parecido y año mayor (ver api/giru_contexto.py).
Eso evita confundir decretos que solo comparten la plantilla (nombramientos).

Ojo: el archivo que trae el repo se calculó sobre una versión anterior del corpus
y es el que se midió con la API. Regenerarlo cambia el orden de las fuentes;
conviene medir antes de reemplazarlo en producción.

Uso (desde la raíz del repo):
    python indexacion/familias_versiones.py                          # muestra el resultado
    python indexacion/familias_versiones.py --salida api/familias_versiones.json
    python indexacion/familias_versiones.py --corpus /ruta/input --umbral 0.6
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def normalizar(texto: str) -> list[str]:
    texto = re.sub(r"^---.*?---", "", texto, count=1, flags=re.S)
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9]+", texto)


def shingles(palabras: list[str], k: int) -> set[tuple[str, ...]]:
    return {tuple(palabras[i:i + k]) for i in range(len(palabras) - k + 1)}


def familias(corpus: Path, k: int = 5, umbral: float = 0.6) -> list[list[str]]:
    archivos = sorted(corpus.rglob("*.md"))
    conjuntos = {}
    for f in archivos:
        s = shingles(normalizar(f.read_text(encoding="utf-8", errors="replace")), k)
        if s:
            conjuntos.setdefault(f.name, set()).update(s)

    # índice invertido: solo se comparan pares que comparten algún shingle
    indice: dict[tuple[str, ...], list[str]] = {}
    for nombre, s in conjuntos.items():
        for x in s:
            indice.setdefault(x, []).append(nombre)
    comunes: dict[tuple[str, str], int] = {}
    for nombres in indice.values():
        if len(nombres) < 2:
            continue
        nombres = sorted(nombres)
        for i in range(len(nombres)):
            for j in range(i + 1, len(nombres)):
                par = (nombres[i], nombres[j])
                comunes[par] = comunes.get(par, 0) + 1

    padre = {n: n for n in conjuntos}

    def raiz(x: str) -> str:
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    for (a, b), n in comunes.items():
        if n / min(len(conjuntos[a]), len(conjuntos[b])) >= umbral:
            padre[raiz(a)] = raiz(b)

    grupos: dict[str, list[str]] = {}
    for n in conjuntos:
        grupos.setdefault(raiz(n), []).append(n)
    return sorted((sorted(g) for g in grupos.values() if len(g) > 1), key=lambda g: g[0])


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera familias_versiones.json")
    ap.add_argument("--corpus", default=str(REPO / "grafo" / "input"))
    ap.add_argument("--k", type=int, default=5, help="palabras por shingle (5)")
    ap.add_argument("--umbral", type=float, default=0.6, help="contenido común mínimo (0,6)")
    ap.add_argument("--salida", default=None, help="archivo JSON de salida (si no, solo muestra)")
    a = ap.parse_args()

    corpus = Path(a.corpus)
    if not corpus.is_dir():
        raise SystemExit(f"No existe el corpus: {corpus}")
    grupos = familias(corpus, a.k, a.umbral)
    print(f"{len(grupos)} grupos con {sum(map(len, grupos))} documentos")
    for g in grupos:
        print("  - " + "\n    ".join(g))
    if a.salida:
        Path(a.salida).write_text(json.dumps(grupos, ensure_ascii=False), encoding="utf-8")
        print(f"\nEscrito {a.salida}")


if __name__ == "__main__":
    main()
