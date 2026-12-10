# Indexación

Cómo generar el índice de GIRU-IA desde el corpus, verificarlo, extraer las vigencias, empaquetarlo y cargarlo en la API.

El índice tiene dos partes independientes:

| Parte | Qué es | Se genera con | Tiempo |
|---|---|---|---|
| **Grafo** (`grafo/output`, `grafo/lancedb`, `grafo/mapping.json`) | Entidades, relaciones, comunidades y trozos de GRAIL. Alimenta el chatbot y las vigencias | `indexacion/indexar.py index` | Horas (LLM) |
| **Buscador** (`buscador/lancedb_buscador`) | Artículos de cada documento con su vector bge-m3. Alimenta `/buscar` y el contexto del chatbot | `buscador/indexar_chunks.py` | Minutos (solo embeddings) |

Del grafo salen además dos productos derivados, que se regeneran después de cada indexación:

| Producto | Se genera con | Para qué |
|---|---|---|
| Vigencias (`grafo/vigencias/`) | `vigencias/postproceso.py` | Relaciones deroga / modifica / complementa entre normas, para la base de datos |
| Familias de versiones (`api/familias_versiones.json`) | `indexacion/familias_versiones.py` | Que el chatbot prefiera la versión vigente de un reglamento. Solo cambia si cambia el corpus |

---

## Troceo por documento

GRAIL v0.1.7 concatena **todos** los documentos en un solo texto y recién después lo corta en trozos de 2.000 tokens. Por eso un trozo podía contener el final de un decreto y el comienzo del siguiente, y los trozos intermedios no indicaban a qué decreto pertenecían.

| | Grafo anterior (run `2026-10-01T10-36-34-73d30`) | Grafo final (run `2026-12-05T01-05-12-37f8a`) |
|---|---|---|
| Trozos que mezclan documentos | 304 de 1.125 (27 %) | **0 de 1.321** |
| Documentos con al menos un trozo propio | 176 de 383 | **383 de 383** |
| Trozos que indican su documento | 0 | **1.321 (todos)** |

Consecuencias que tenía: acciones de vigencia atribuidas al decreto equivocado (caso 488/2026 frente a 106/2023), citas que nombraban un documento con texto de otro (383/2023 frente a 321/2023) y listas de derogación cortadas sin saber de qué decreto eran.

`indexacion/indexar.py` reemplaza a `python -m grail.cli.main` y aplica tres correcciones en memoria, sin modificar GRAIL ni la carpeta `input/`:

1. **`giru_troceo`**: trocea cada archivo por separado, así que ningún trozo cruza documentos. Además, cada trozo empieza con un marcador que el prompt de extracción (`grafo/prompts/entity_relation.py`) usa para atribuir cada acción al decreto correcto:

   ```
   [DOCUMENTO: DECRETO 383/2023 | 383.2023 DECRETO - Promulga ROAS]
   ```

   El identificador se deduce del nombre del archivo y se contrasta con la carpeta de año. Se deduce en 312 de 383 archivos; los otros 71 llevan solo el nombre del archivo (`[DOCUMENTO: Reglamento_General_22 usuarios_biblioteca]`). Se pueden completar a mano en `grafo/identificadores.csv`.

2. **`giru_dedup`**: corrige los dos defectos de la fusión de entidades duplicadas de GRAIL (el que hacía desaparecer grupos enteros, como el VTR, y el que dejaba relaciones apuntando a entidades inexistentes). Detalle en [ARQUITECTURA.md](ARQUITECTURA.md#parches-sobre-grail).

3. **`giru_tokens`**: registra los tokens de cada llamada en `grafo/tokens_indexacion.jsonl`, para proyectar el costo de indexar con un proveedor de pago (`indexacion/resumir_tokens.py` los suma por etapa).

Las dos primeras se pueden desactivar (`--sin-marcador`, `--sin-parche-dedup`); no se recomienda.

---

## Procedimiento

Todo ocurre en una **instancia independiente**: una carpeta con su propio código, corpus, librerías, índice del buscador, configuración, sesiones y puerto. Así, la API de producción sigue funcionando hasta que el índice nuevo esté validado.

### 0. Armar la instancia

**Windows (servidor de la universidad)**, con el repo clonado (por ejemplo en `C:\Users\investigadores\giru-ia`):

```powershell
cd C:\Users\investigadores\giru-ia
powershell -ExecutionPolicy Bypass -File despliegue\preparar_carpeta.ps1 -Destino C:\Users\investigadores\GIRU_nuevo -Corpus <carpeta con los .md>
```

El script:

1. Copia el código del repo a la carpeta nueva.
2. Copia el corpus (`-Corpus`) a `grafo\input` y comprueba que estén todos los `.md`.
3. Copia el índice del buscador (`-Buscador`; `""` para no copiarlo y generarlo en el paso 7).
4. Instala las librerías en `<destino>\libs` con el Python firmado (`py -3.12`). Para reutilizar otras: `-SitePackages <ruta>\Lib\site-packages`.
5. Crea `.env` con una clave propia, el puerto 8001 (`-Puerto`) y todas las rutas apuntando dentro de la carpeta nueva. Deja `llm.cache_enabled: true` en `grafo\grail.yaml` para la indexación.
6. Crea `entorno.ps1`, que se carga en **cada ventana nueva** de PowerShell y define los comandos de los pasos siguientes:

```powershell
cd C:\Users\investigadores\GIRU_nuevo
. .\entorno.ps1
api --check          # librerías, GRAIL y API cargan
```

| Comando | Hace |
|---|---|
| `idx <subcomando> .` | GRAIL con las correcciones, parado en `grafo\` (`idx --revisar .`, `idx index .`, `idx status .`) |
| `verificar` | Revisa el índice de la instancia |
| `vigencias` | Post-proceso de vigencias sobre el run actual |
| `familias` | Calcula las familias de versiones del corpus de la instancia |
| `api` | Levanta la API de la instancia |
| `empaquetar --salida <zip>` | Arma el paquete del índice |

**Linux**: los mismos pasos a mano (copiar el corpus a `grafo/input`, entorno virtual con `pip install -r requirements.txt`, `.env` con las rutas de la instancia y `cache_enabled: true`) y, en vez de los atajos:

| Atajo de Windows | Linux, desde la raíz del repo |
|---|---|
| `idx index .` | `cd grafo && python ../indexacion/indexar.py index .` |
| `verificar` | `python indexacion/empaquetar_indice.py --grafo grafo --buscador buscador --solo-verificar` |
| `vigencias` | `python vigencias/postproceso.py` |
| `familias` | `python indexacion/familias_versiones.py` |
| `api` | `python run_api.py` |

### 1. Revisar el troceo (sin LLM, menos de un minuto)

```powershell
idx --revisar .
```

Muestra la comparación con el troceo original de GRAIL y escribe `grafo\troceo_revision.csv` (una fila por documento: identificador deducido, marcador, cantidad de trozos y tokens). Tiene que terminar en `RESULTADO: OK — ningún trozo mezcla documentos`.

Revisar en el CSV la columna `identificador`. Para corregir o completar alguno, editar `grafo\identificadores.csv` y repetir `idx --revisar .`. Columnas:

| Columna | Valor |
|---|---|
| `archivo` | Nombre del `.md` |
| `identificador` | Vacío = el deducido del nombre, si lo hay; `-` = ninguno; otro valor = ese. Ejemplos: `DECRETO 022/1978`, `REGLAMENTO GENERAL N° 22` |
| `carpeta` | Año. Distingue archivos con el mismo nombre en dos años (por ejemplo, `Decreto-009-03 Regl Carrera Academica version corregida.md`, que está en 2002 y en 2003) |

Usar `DECRETO NNN/AAAA` siempre que se conozca el decreto: es la forma que el prompt exige para las normas y la que usa el post-proceso de vigencias.

### 2. Comprobaciones previas

1. **Embeddings por la ruta que usa GRAIL** (falló en el servidor en agosto):
   ```powershell
   Invoke-RestMethod -Uri http://localhost:11434/v1/embeddings -Method Post -ContentType 'application/json' -Body '{"model":"bge-m3","input":"hola"}'
   ```
   Si no devuelve vectores, no indexar: actualizar Ollama, `ollama pull bge-m3`, reiniciar y repetir.
2. **Modelo de indexación creado.** `ollama list` debe mostrar `qwen2.5-72b-ctx24k`. Si no:
   ```powershell
   ollama pull qwen2.5:72b
   ollama create qwen2.5-72b-ctx24k -f grafo\Modelfile-qwen72b-ctx24k
   ```
   El Modelfile solo amplía la ventana de contexto a 24.576 tokens; sin eso, Ollama recorta en silencio los trozos largos.
3. **`OLLAMA_NUM_PARALLEL=3`** (igual a `llm.concurrent_requests` de `grail.yaml`) y Ollama reiniciado. `ollama ps` vacío.
4. **`llm.cache_enabled: true`** en `grafo\grail.yaml` (el script ya lo dejó así).
5. **VRAM.** El 72b con contexto de 24k y 3 consultas simultáneas ocupa unos 71 GB. Si la API de producción comparte la GPU con el 32b (unos 28 GB), no caben ambos en 96 GB: detener la API de producción durante la indexación (el backend usa su búsqueda de respaldo).
6. **Disco:** unos 3 GB libres (librerías, GraphML de ~110 MB y caché de LLM).

### 3. Indexar

```powershell
idx index . 2>&1 | Tee-Object $GIRU\indexacion.log
```

Al inicio tienen que aparecer estas líneas:

```
[GIRU] troceo por documento ACTIVO (marcador=sí, ids manuales=...identificadores.csv)
[GIRU] registro de tokens ACTIVO -> ...tokens_indexacion.jsonl
[GIRU] corrección de dedup ACTIVA (giru_dedup)
  ◆  [GIRU] Troceo por documento: 383 documentos -> 1321 trozos, ninguno cruza documentos
```

Si no aparecen, se está indexando con GRAIL sin las correcciones: cortar y revisar el comando. En PowerShell 5.1, algunas líneas pueden salir en rojo como `NativeCommandError`: es solo el registro de GRAIL saliendo por stderr, no un fallo.

**Duración de referencia:** la indexación final (383 documentos, 1.321 trozos, `qwen2.5-72b-ctx24k`, 3 consultas en paralelo, RTX PRO 6000 de 96 GB) tomó **1.150 minutos (unas 19 horas)**.

**Si se corta** (Ctrl+C, reinicio, corte de luz): abrir una ventana, `. .\entorno.ps1` y lanzar exactamente el mismo comando. Con `cache_enabled: true` retoma desde el caché sin repetir llamadas. No cambiar prompts, modelo, `grail.yaml` ni `identificadores.csv` entre medio: cualquier cambio invalida el caché de los trozos afectados.

### 4. Verificar

```powershell
verificar
```

Debe terminar en `Verificación OK`. Valores de la indexación final, como referencia:

| Campo | Indexación final | Qué revisar |
|---|---|---|
| `troceo.trozos` / `trozos_con_marcador` | 1.321 / 1.321 | Iguales |
| `troceo.trozos_que_cruzan_documentos` | 0 | Siempre 0 |
| `relaciones_colgando` | 0 | 0 (el grafo anterior tenía 668) |
| `relaciones_por_tipo` | DEROGA 162, MODIFICA 131, COMPLEMENTA 5, REFERENCIA 1.236, RELATED 14.475 | Que haya relaciones de vigencia |
| Entidades / relaciones / comunidades / reportes | 8.250 / 16.009 / 177 / 179 | Del mismo orden |
| `lancedb_grafo` | `entity_descriptions` | Una tabla con columna de vectores |
| `buscador_trozos` | 7.768 | Del mismo orden |

Si dice que la tabla de lancedb no tiene vectores (o una consulta cascade falla con `There is no vector column in the data`), los embeddings fallaron durante el index. Se reparan sin reindexar, en minutos:

```powershell
cd $GIRU\grafo; py -3.12 ..\indexacion\reparar_vectores.py; cd $GIRU
```

Luego, **volver a `cache_enabled: false`** en `grafo\grail.yaml`: con el caché encendido, la API respondería preguntas repetidas desde disco.

Tokens consumidos (para proyectar costos en la nube):

```powershell
py -3.12 $GIRU\indexacion\resumir_tokens.py $GIRU\grafo\tokens_indexacion.jsonl --csv $GIRU\tokens_por_etapa.csv
```

### 5. Vigencias

```powershell
vigencias
```

Lee el run de `grafo\output\current.json` y escribe en `grafo\vigencias\`:

| Archivo | Contenido |
|---|---|
| `vigencias_relaciones.json` | Un par por fila: `origen`, `efecto` (DEROGA, MODIFICA, COMPLEMENTA), `destino`, años, método y confianza de la dirección, y `evidencia` (texto de la relación en el grafo) |
| `vigencias_normas.json` | Una fila por norma: `anio_fin` y `derogada_por` si fue derogada, `modificada_por`, `complementada_por` |
| `reporte_vigencias.txt` | Auditoría: conteos, conflictos de tipo y pares descartados para revisión manual |

Resultado de la indexación final: 216 relaciones entre 263 normas, 137 normas con `anio_fin` (111 con dirección de confianza alta), 67 pares descartados por dirección indeterminable y 8 pares con conflicto de tipo (DEROGA y MODIFICA a la vez). Cómo funciona, en [ARQUITECTURA.md](ARQUITECTURA.md#vigencias).

Antes de enviar una entrega nueva a la base de datos, compararla con la anterior: las relaciones que desaparezcan o cambien de dirección se revisan una por una. Las correcciones manuales de entregas anteriores no se aplican solas.

### 6. Probar con la API de la instancia

```powershell
api          # http://localhost:8001 ; la de producción sigue en 8000
```

Revisar a mano, al menos:

| Pregunta | Esperado |
|---|---|
| "¿Qué es el VTR?" | Veces Tomado el Ramo, con cita a `Riesgo-Academico-2024.md` |
| "¿Qué decretos deroga el 383/2023?" | La lista de derogaciones del decreto |
| "¿Cuál es el reglamento orgánico de la administración superior vigente?" | El más reciente del corpus, no una versión derogada |
| `/buscar` con "reglamento de votaciones" | Los decretos de votaciones primero |

Si las dos APIs corren a la vez sobre la misma GPU, se reparten el ancho de banda: medir los tiempos con una sola levantada. Para comparar versiones de forma sistemática se usó un conjunto de 141 preguntas congeladas; ese kit de medición no forma parte de este repo y lo conserva el equipo de IA.

### 7. Buscador (solo si cambió el corpus)

```powershell
cd $GIRU\buscador
py -3.12 indexar_chunks.py $GIRU\grafo\input --solo-cortar     # revisar el corte (chunks_revision.jsonl)
py -3.12 indexar_chunks.py $GIRU\grafo\input --db lancedb_buscador
cd $GIRU
```

### 8. Familias de versiones (solo si cambió el corpus)

```powershell
familias                                            # muestra los grupos
familias --salida $GIRU\api\familias_versiones.json  # los guarda para la API
```

El archivo del repo es el que se midió con la API en producción. Regenerarlo cambia qué versión de un reglamento aparece primero en las fuentes: revisar las preguntas del paso 6 antes de adoptarlo.

### 9. Empaquetar

```powershell
empaquetar --con-corpus --salida C:\Users\investigadores\indice_GIRU-IA_<run>.zip
```

| Opción | Agrega |
|---|---|
| `--con-corpus` | `grafo/input` (los `.md`). La API responde sin él, pero hace falta para reindexar, regenerar el buscador o las familias. Recomendado al entregar al equipo |
| `--con-graphml` | El GraphML (~110 MB), solo para visualizar el grafo (Gephi, yEd) |
| `--cache-emb <carpeta>` | Los vectores del corpus guardados con `GIRU_CACHE_EMB_DIR`; acelera el primer arranque en CPU |

`grafo/vigencias/` entra siempre que exista. El paquete lleva `INDICE.json` con el run, los modelos, los conteos y el sha256 de cada archivo. Se descomprime en la raíz del repo. **No subirlo a GitHub** (ver la sección "Datos" del [README](../README.md#8-datos-índice-y-corpus)).

### 10. Pasar a producción

Dos opciones:

- **La instancia pasa a ser producción:** detener la API de producción, poner `GIRU_PUERTO=8000` y la clave que usa el backend en el `.env` de la instancia, y levantarla con `api`.
- **Cargar el índice en otra instalación:** descomprimir el paquete en su raíz y reiniciar su API.

En ambos casos, revisar `/diagnostico`: los conteos tienen que coincidir con `INDICE.json`. Si una API se deja corriendo y solo se cambian los archivos, llamar a `POST /cache/limpiar`; sin eso, sigue respondiendo con el grafo que tiene en memoria.

---

## Indexar en la nube (sin GPU)

Con el perfil `despliegue/perfiles/nube_api`, `llm.yaml` dirige también la indexación al proveedor de pago. Consumo medido en la indexación final (`resumir_tokens.py`):

| Etapa | Llamadas | Tokens de entrada | Tokens de salida |
|---|---|---|---|
| Extracción de entidades y relaciones | 1.311 | 14.856.855 | 3.907.215 |
| Reportes de comunidad | 173 | 1.098.150 | 169.283 |
| Resumen de descripciones | 565 | 1.061.823 | 389.024 |
| Deduplicación de entidades | 71 | 298.907 | 57.779 |
| Corrección de JSON | 3 | 6.560 | 1.569 |
| **Total LLM** | **2.123** | **17.322.295** | **4.524.870** |
| Embeddings (bge-m3) | 1.694 | 1.939.700 | — |

Son tokens del tokenizador de Qwen 2.5; con otro modelo el conteo cambia algo. Los embeddings siguen en Ollama (bge-m3 en CPU; tarda más que con GPU, pero no es el cuello de botella).

Un modelo distinto del 72b produce un grafo distinto: comparar la extracción de vigencias con el Excel de Secretaría General antes de adoptarlo.

## Agregar o cambiar documentos

Para pocos documentos, GRAIL tiene comandos incrementales (`append`, `edit`, `delete`). A través de `indexar.py` también quedan troceados por documento:

```powershell
idx append . ruta\al\nuevo.md
```

Después: regenerar el buscador (paso 7), las familias (paso 8), las vigencias (paso 5) y reiniciar la API o llamar a `POST /cache/limpiar`.
