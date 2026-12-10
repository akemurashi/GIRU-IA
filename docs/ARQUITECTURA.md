# Arquitectura

## Componentes

```
                         ┌───────────────────────────── API (api/, FastAPI :8000) ─────────────────────────────┐
 backend ── HTTP ──────▶ │ /preguntar ──▶ GRAIL cascade ──▶ entidades + relaciones del grafo                   │
  (X-API-Key)            │                    │            + artículos del buscador (opción B) ──▶ LLM ──▶ citas │
                         │ /buscar ────▶ buscador (LanceDB de artículos, coseno + BM25, agrupado por documento) │
                         │ /sesiones ──▶ JSON por conversación (sesiones_datos/)                               │
                         └────────────────────────────────────────────────────────────────────────────────────┘
                                         │                                   │
                         Ollama: bge-m3 (embeddings)             LLM: qwen2.5:32b en Ollama, o API de pago

 indexación (offline):  grafo/input/*.md ──▶ indexacion/indexar.py (GRAIL + correcciones) ──▶ grafo/output, grafo/lancedb
                        grafo/input/*.md ──▶ buscador/indexar_chunks.py ──────────────────▶ buscador/lancedb_buscador
                        grafo/output ─────▶ vigencias/postproceso.py ────────────────────▶ grafo/vigencias (base de datos)
                        grafo/input/*.md ──▶ indexacion/familias_versiones.py ───────────▶ api/familias_versiones.json
```

| Pieza | Qué guarda | Para qué |
|---|---|---|
| Grafo de GRAIL | 8.250 entidades (normas, cargos, unidades, procesos…), 16.009 relaciones, 177 comunidades con 179 reportes, 1.321 trozos de texto | Conectar información: qué norma deroga a cuál, qué unidad hace qué. Base del chatbot y de las vigencias |
| Buscador | ~7.770 artículos (un trozo por artículo, con título, sección y año) con vector bge-m3 | Localizar documentos (`/buscar`) y darle al chatbot texto citable con su ubicación |
| Sesiones | Un JSON por conversación | Memoria del chatbot por sesión |

## Por qué dos índices

El índice vectorial de GRAIL contiene **entidades**, no documentos: sirve para conectar información (chatbot), no para localizar documentos (buscador). Por eso `/buscar` usa un índice propio de artículos, independiente del grafo. No es una deficiencia de GRAIL, sino una diferencia de propósito.

## Flujo de una pregunta (`/preguntar`, modo cascade)

1. GRAIL busca las entidades del grafo más cercanas a la pregunta y sus relaciones.
2. **Opción B** (`GIRU_CONTEXTO_CHUNKS=1`): en vez de los trozos de 2.000 tokens de GRAIL, el contexto se llena con **artículos del buscador**, puntuados contra la pregunta (coseno + BM25). Los documentos que también trajo el grafo reciben un bono, y entre versiones del mismo reglamento se prefiere la vigente (`GIRU_PREFERIR_VIGENTE=1`). Cada artículo llega al modelo con su nombre de archivo, sección y año.
3. El LLM redacta con el prompt `grafo/prompts/local_search.py` (identidad Don Fede, reglas de siglas y de vigencia) y cierra con un bloque `<citas>` de texto literal.
4. `giru_citas` separa ese bloque, comprueba que cada cita exista literalmente en el texto que se le dio al modelo y en el documento, y descarta las que no. Las verificadas viajan en `fuentes[].fragmento`.
5. Las fuentes se ordenan por la evidencia de los fragmentos que llegaron al modelo y se acotan a 5.

## Resultados medidos (evidencia)

| Cambio | Efecto medido |
|---|---|
| Caché de artefactos y embeddings (`giru_cache`) | 5 preguntas simultáneas: 189 s → 36 s en total (5,3×). Los "2 minutos por respuesta" eran re-embeber el corpus en cada consulta, no el modelo |
| qwen2.5:32b para responder | Mediana 10,2 s (14b: 5,7 s; 72b: 16,4 s). El 14b cortaba listas de derogación; el 32b listó 16 derogaciones del 383/2023, una más que el 72b |
| Semáforo en vez de lock exclusivo | 5 consultas a la vez sin errores; 3 en paralelo es el óptimo de espera por usuario |
| Citas verificadas | 0 citas falsas en todas las evaluaciones |
| Opción B | Documento correcto o de su familia como primera fuente: 50 % → 70 % (141 preguntas) |
| Troceo por documento | 304 de 1.125 trozos mezclaban documentos → 0 de 1.321 (ver [INDEXACION.md](INDEXACION.md)) |
| Grafo final frente al anterior (141 preguntas, 06-12-2026) | Respuestas con cita verificada: 97 → 102; citas verificadas: 126 → 139; 0 citas falsas en ambos; mediana 20,6 s → 22,2 s |

## Parches sobre GRAIL

GRAIL está fijado en **v0.1.7** (`requirements.txt`). El proyecto no modifica la librería instalada: corrige funciones **en memoria** al arrancar la API o al indexar. Antes de actualizar GRAIL, revisar cada fila; si la función cambió, el parche puede fallar en silencio o dejar de aplicar.

| Módulo | Función de GRAIL que reemplaza o envuelve | Por qué |
|---|---|---|
| `api/giru_cache.py` | `grail.query.retrieval.load_artifacts_for_search` y `grail.core.load_artifacts_for_search`; `EmbeddingClient.embed_safe` (solo `tag="cascade_chunk_embed"`) | GRAIL relee todos los parquet y re-embebe todos los trozos en cada consulta |
| `api/giru_recuperacion.py` | `grail.query.cascade_search.CascadeSearch` (fábrica) y `cascade_search.build_text_unit_context` | `top_k_rescue` no se puede configurar desde `grail.yaml`; ranking y nombres de fuente (opcionales) |
| `api/giru_contexto.py` | `CascadeSearch.asearch` y `cascade_search.build_text_unit_context` | Opción B: contexto con artículos del buscador. Debe activarse después de `giru_recuperacion` |
| `api/giru_identidad.py` | `PromptRegistry.build` (parámetro `assistant_name`) y el prompt del modo agent | Que el chatbot se presente como Don Fede |
| `indexacion/giru_troceo.py` | `FileLoader.build_text_units` | GRAIL concatena todos los documentos antes de trocear; un trozo podía mezclar dos |
| `indexacion/giru_dedup.py` | `grail.indexing.entity_dedup.apply_merges` | Dos defectos de la fusión de duplicados (abajo) |
| `run_api.py`, `indexacion/indexar.py` | `plistlib` (sustituto vacío, solo si no se puede importar) | Windows App Control bloquea `pyexpat`, que entra por graspologic → matplotlib |

Los parches de la API se activan en `grail_svc.grail()` **antes** de construir la instancia de GRAIL. Varios dependen de que GRAIL importe ciertos nombres *dentro* de funciones (por ejemplo, `core.search()` importa `CascadeSearch` al ejecutarse); por eso basta con reemplazar el atributo del módulo.

### Los dos defectos de la fusión de duplicados

GRAIL deduplica entidades con un juez LLM que propone grupos `{canonical_name, canonical_original, aliases}`.

1. **Sobrescritura.** Si el juez elige como nombre canónico el de uno de los alias, la entidad renombrada pisa al alias y luego el bucle de alias la borra: desaparece el grupo entero. Caso real: "VECES TOMADO EL RAMO (VTR)" desapareció y el chatbot respondía que no había información sobre el VTR.
2. **Relaciones colgando.** Si el canónico es un nombre nuevo, la entidad original se renombra, pero `canonical_original` no está en `aliases` y sus relaciones no se re-mapean: quedan apuntando a un nombre que ya no existe. En el grafo anterior: 108 nombres huérfanos y 668 relaciones colgando; 80 de esos nombres tienen una entidad casi igual que sí existe (por ejemplo, "COMISIÓN UNIVERSITARIA (C.U.)" frente a "COMISIÓN UNIVERSITARIA").

`giru_dedup` corrige ambos. El primero ya se corregía con `parche_dedup.py` (que editaba el archivo instalado); el segundo es nuevo en esta versión.

### Otros comportamientos de GRAIL que conviene conocer

- **La dirección de las relaciones se pierde:** el parser guarda `tuple(sorted((origen, destino)))`, es decir, en orden alfabético. La dirección de las vigencias se reconstruye en `vigencias/postproceso.py` (año, verbo de la descripción y número de decreto).
- **El parser no valida los tipos de entidad:** la disciplina de tipos depende solo del prompt.
- **`referencia` y los ids de trozo son uuid4 aleatorios:** cambian en cada reindexación; nunca usarlos como llave. La llave es el nombre de archivo.
- **Contexto de Ollama:** si `local_max_tokens + response_max_tokens` no cabe en el contexto con que cargó el modelo, Ollama recorta en silencio y se pierde primero la tabla de entidades.
- **Caché de LLM** (`llm.cache_enabled`): un JSON por respuesta, cuya llave es el modelo más los mensajes exactos. Útil para retomar una indexación; arruina una medición si queda encendido.

## Vigencias

Las vigencias no son un módulo aparte: salen del **mismo grafo** del chatbot, en dos etapas.

**1. Extracción (durante la indexación).** El prompt `grafo/prompts/entity_relation.py` pide al modelo:

- Tipar cada decreto, reglamento, estatuto o resolución como `NORMA`, con nombre canónico `DECRETO NNN/AAAA` cuando se conoce el número.
- Usar un vocabulario cerrado de relaciones entre normas: `DEROGA` (deja sin efecto), `MODIFICA` (cambia artículos, sigue vigente), `COMPLEMENTA` (agrega sin cambiar) y `REFERENCIA` (solo la cita en los vistos). `REEMPLAZA` se eliminó del vocabulario a propósito: confundía al modelo y la base de datos no la usa.
- Atribuir cada acción al decreto que la ejecuta, gracias al marcador `[DOCUMENTO: …]` con que empieza cada trozo (`giru_troceo`). Sin el marcador, el modelo atribuía derogaciones al decreto citado en vez de al que deroga.

**2. Post-proceso (`vigencias/postproceso.py`).** GRAIL guarda la dirección de cada relación en orden alfabético, así que el post-proceso:

1. Filtra el subgrafo `NORMA → NORMA` con relaciones `DEROGA`, `MODIFICA` y `COMPLEMENTA`, y descarta normas externas (leyes, DFL, Código del Trabajo) y autorreferencias.
2. Normaliza el nombre de cada norma (`10-D-82`, `D.R. 445/2021`, `DECRETO 383/2023` → `DECRETO NNN/AAAA`).
3. Reconstruye la dirección: por **año** (el decreto más nuevo es el origen; confianza alta), si no por la **descripción** (la norma que sigue al verbo "deroga", "modifica"… es el destino; media) y si no por **número** dentro del mismo año (baja). Lo que no se puede determinar va al reporte; nunca se adivina.
4. Arma una fila por norma: `anio_fin` y `derogada_por` (la derogación más antigua), `modificada_por` y `complementada_por`.

Semántica acordada con la base de datos: **solo `DEROGA` llena `anio_fin`**; `MODIFICA` y `COMPLEMENTA` no terminan la vigencia. **`anio_fin` nulo significa "sin derogación conocida en el corpus", no "vigente"**: una norma puede haber sido derogada por un decreto que no está digitalizado.

Validación contra el Excel de Secretaría General (coincidencia exacta de par, tipo y dirección):

| Grafo | Sobre todo el Excel | Descontando relaciones con documentos fuera del corpus |
|---|---|---|
| Anterior (run `2026-10-01…`) | 61,0 % | 68,3 % |
| Final (run `2026-12-05…`) | **65,9 %** | **73,0 %** |

Limitaciones conocidas: 67 pares con dirección indeterminable (algunos son artículos leídos como normas, "ARTÍCULO N", o reglamentos citados solo por nombre), 8 pares con conflicto de tipo (DEROGA y MODIFICA sobre el mismo par) y normas derogadas que el modelo tipó como MODIFICA. La entrega a la base de datos se revisa a mano antes de cargarla.

## Decisiones vigentes

- El grafo se indexa con **qwen2.5:72b** (mejor extracción) y las consultas se responden con **qwen2.5:32b** (más rápido y con mejores citas que el 72b).
- La cita es a nivel de **documento** (nombre de archivo), con el artículo como dato opcional (`seccion`). No hay número de página: el OCR no marca páginas.
- Si la IA no responde, el backend usa su búsqueda híbrida propia.
- En AWS se descartó la GPU propia (11-11-2026). Las opciones en evaluación son una API de pago y Bedrock (escenarios C y D de [DESPLIEGUE.md](DESPLIEGUE.md)).
