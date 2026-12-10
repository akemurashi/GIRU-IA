"""
busqueda.py — Búsqueda híbrida (coseno + BM25) sobre el índice de chunks (GIRU-IA).
 
Uso como módulo (la API lo importará):
    from busqueda import Buscador
    b = Buscador(r"C:\\...\\buscador\\lancedb_buscador")   # carga una vez al arrancar
    b.buscar("plazo para apelar una nota", k=50)            # -> [{"documento", "puntaje"}, ...]
 
Uso de prueba desde consola:
    py -3.12 busqueda.py "renta vitalicia de profesores"
"""
from __future__ import annotations
 
import os
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
 
import httpx
import lancedb
import numpy as np
 
OLLAMA = os.getenv("GIRU_OLLAMA", "http://localhost:11434").rstrip("/") + "/api/embed"
MODELO = "bge-m3"
RUTA_DEFECTO = Path(__file__).resolve().parent / "lancedb_buscador"
 
 
# ----------------------------------------------------------------- texto -> tokens (BM25)
def tokens(texto: str) -> list[str]:
    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")          # sin tildes
    return [w.lstrip("0") or "0" if w.isdigit() else w                    # "019" == "19"
            for w in re.findall(r"\w+", t) if len(w) > 1 or w.isdigit()]
 
 
class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.largos = np.array([0] * len(docs), dtype=np.float32)
        self.indice: dict[str, list[tuple[int, int]]] = defaultdict(list)   # término -> [(doc, tf)]
        for i, d in enumerate(docs):
            tf = Counter(tokens(d))
            self.largos[i] = sum(tf.values())
            for term, n in tf.items():
                self.indice[term].append((i, n))
        self.n = len(docs)
        self.prom = float(self.largos.mean()) if self.n else 0.0
 
    def puntuar(self, consulta: str) -> np.ndarray:
        s = np.zeros(self.n, dtype=np.float32)
        for term in set(tokens(consulta)):
            post = self.indice.get(term)
            if not post:
                continue
            idf = math.log(1 + (self.n - len(post) + 0.5) / (len(post) + 0.5))
            ids = np.fromiter((p[0] for p in post), dtype=np.int64)
            tf = np.fromiter((p[1] for p in post), dtype=np.float32)
            den = tf + self.k1 * (1 - self.b + self.b * self.largos[ids] / self.prom)
            s[ids] += idf * tf * (self.k1 + 1) / den
        return s
 
 
# ----------------------------------------------------------------- buscador
class Buscador:
    def __init__(self, ruta: str | Path = RUTA_DEFECTO, alfa: float = 0.5):
        df = lancedb.connect(str(ruta)).open_table("chunks").to_pandas()
        self.documentos = df["documento"].to_numpy()
        self.textos = df["texto"].to_numpy()          # reservado para uso futuro (fragmento)
        m = np.vstack(df["vector"].to_numpy()).astype(np.float32)
        self.matriz = m / np.linalg.norm(m, axis=1, keepdims=True)
        self.bm25 = BM25(df["texto_embed"].tolist())
        self.alfa = alfa
 
    @staticmethod
    def embeber(texto: str) -> np.ndarray:
        r = httpx.post(OLLAMA, json={"model": MODELO, "input": [texto]}, timeout=60)
        r.raise_for_status()
        v = np.asarray(r.json()["embeddings"][0], dtype=np.float32)
        return v / np.linalg.norm(v)
 
    def buscar(self, consulta: str, k: int = 50) -> list[dict]:
        cos = self.matriz @ self.embeber(consulta)
        bm = self.bm25.puntuar(consulta)
        cos_n = np.clip(cos, 0, None) / max(float(cos.max()), 1e-9)
        bm_n = bm / max(float(bm.max()), 1e-9)
        score = self.alfa * cos_n + (1 - self.alfa) * bm_n
 
        vistos: set[str] = set()
        salida: list[dict] = []
        for i in np.argsort(-score):                  # mejor chunk de cada documento
            doc = self.documentos[i]
            if doc in vistos:
                continue
            vistos.add(doc)
            salida.append({"documento": str(doc), "puntaje": round(float(score[i]), 4),
                           "_chunk": int(i)})         # interno: permite obtener el fragmento
            if len(salida) == k:
                break
        return salida
 
 
if __name__ == "__main__":
    consulta = " ".join(sys.argv[1:]) or "renta vitalicia de profesores"
    b = Buscador()
    for r in b.buscar(consulta, k=10):
        frag = b.textos[r["_chunk"]][:110].replace("\n", " ")
        print(f"{r['puntaje']:.3f}  {r['documento']}\n        {frag}...")