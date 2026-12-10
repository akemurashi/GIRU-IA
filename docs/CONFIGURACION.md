# Configuración

Hay dos lugares de configuración:

- **Variables de entorno** (`.env`): comportamiento de la API. Se leen **solo al arrancar**; cualquier cambio exige reiniciar.
- **`grafo/grail.yaml`** (y los `.yaml` de perfil que se copien a `grafo/`): modelos, indexación y presupuesto de contexto de GRAIL.

En la columna "Prod." está el valor en producción al 04-12-2026. Confirmarlo siempre en `GET /diagnostico`, que muestra lo que la API realmente cargó.

## Variables de entorno

### Básicas

| Variable | Por defecto | Prod. | Qué hace |
|---|---|---|---|
| `GIRU_API_KEY` | (vacía = sin clave) | definida | Clave que el backend envía en `X-API-Key`. Vacía solo en pruebas |
| `GIRU_PROYECTO` | `<repo>/grafo` | | Carpeta del proyecto GRAIL (`grail.yaml`, `output/`, `lancedb/`) |
| `GIRU_BUSCADOR` | `<repo>/buscador` | | Carpeta con `busqueda.py` y `lancedb_buscador/` |
| `GIRU_SESIONES` | `<proyecto>/sesiones_datos` | | Carpeta de las conversaciones (un JSON por sesión). Debe ser persistente y respaldarse |
| `GIRU_OLLAMA` | `http://localhost:11434` | | Ollama para los embeddings `bge-m3` de la API y del buscador |
| `GIRU_MODELO_EMB` | `bge-m3` | | No cambiar sin reindexar todo |
| `GIRU_CORS` | `*` | | Orígenes permitidos, separados por coma |
| `GIRU_PUERTO` | `8000` | `8000` | Puerto de la API. Otro valor permite levantar una instancia de prueba junto a la de producción |
| `GIRU_CALENTAR` | `1` | `1` | `0` = no precalentar al arrancar (la primera consulta tarda más) |

### Chatbot

| Variable | Por defecto | Prod. | Qué hace |
|---|---|---|---|
| `GIRU_MODO` | `cascade` | `cascade` | Modo de búsqueda por defecto de las sesiones nuevas (`local`, `cascade`, `global`, `document`, `agent`) |
| `GIRU_CONCURRENCIA` | `3` | `3` | Consultas simultáneas al LLM. Con Ollama, igual a `OLLAMA_NUM_PARALLEL`; con API de pago, según el límite del proveedor |
| `GIRU_HISTORIAL` | `20` | | Mensajes previos de la sesión que se le pasan al modelo |
| `GIRU_MAX_FUENTES` | `5` | `5` | Fuentes devueltas por respuesta, ya ordenadas (`0` = sin tope) |
| `GIRU_NOMBRE_ASISTENTE` | `Don Fede` | | Nombre con que se presenta el chatbot |
| `GIRU_CONTEXTO_CHUNKS` | `0` | **`1`** | **Opción B**: el modelo lee artículos del buscador (con nombre de archivo, sección y año) en vez de los trozos de 2.000 tokens de GRAIL. Subió de 50 % a 70 % la tasa de documento correcto o de su familia |
| `GIRU_CHUNKS_POR_DOC` | `4` | | Tope de artículos por documento en el contexto |
| `GIRU_BONO_GRAFO` | `0.15` | | Bono a los documentos que también trajo el grafo |
| `GIRU_DOCS_GRAFO` | `8` | | Cuántos trozos de GRAIL dan ese bono |
| `GIRU_PREFERIR_VIGENTE` | `0` | **`1`** | Entre versiones del mismo reglamento, baja un poco el puntaje de las antiguas. No se aplica si la pregunta nombra un decreto o un año, o pide lo antiguo |
| `GIRU_PENA_ANTIGUA` | `0.10` | | Resta a un documento que tiene una versión posterior |
| `GIRU_PENA_DEROGADA` | `0.10` | | Resta extra si además está marcado como derogado |
| `GIRU_FAMILIAS` | `api/familias_versiones.json` | | Grupos de versiones del mismo texto. Depende del corpus |
| `GIRU_ESTADOS` | (vacía) | | `estado_documentos.json` de la entrega a la base de datos, para marcar derogados |
| `GIRU_INPUT` | `<proyecto>/input` | | Corpus, solo para `GIRU_ATRIBUCION` |

### Experimentales (apagadas)

No están activas en producción. Las dos primeras llaman a Ollama directamente para generar texto, así que no sirven con un LLM por API de pago.

| Variable | Qué hace |
|---|---|
| `GIRU_EXPANSION=1` (+ `GIRU_EXPANSION_LLM`, `GIRU_EXPANSION_MODELO`, `GIRU_GLOSARIO`) | Reformula la pregunta y expande siglas antes de buscar |
| `GIRU_ATRIBUCION=1` (+ `GIRU_ATRIB_MODELO`, `GIRU_ATRIB_CANDIDATOS`, `GIRU_ATRIB_AFIRMACIONES`) | Segunda pasada que busca un artículo de respaldo para cada afirmación; llena `respaldo` |
| `GIRU_TOP_K_RESCATE` | Fragmentos que cascade rescata por texto fuera del grafo (GRAIL lo fija en 5). Medido: sin efecto |
| `GIRU_RESPETAR_RANKING=1` | Conserva el orden BM25 + coseno de cascade en vez de reordenar por entidades. Medido: empate |
| `GIRU_NOMBRE_EN_FUENTES=1` | Agrega el nombre de archivo a los trozos de GRAIL (redundante con la opción B) |

### Despliegue en la nube

| Variable | Qué hace |
|---|---|
| `GIRU_CACHE_EMB_DIR` | Guarda en disco los vectores del corpus que cascade calcula al arrancar y los reutiliza en los arranques siguientes. Útil con `bge-m3` en CPU. Se invalida sola si cambia el índice |
| `GIRU_OLLAMA_V1` | Ruta compatible con OpenAI de Ollama, para los perfiles de `despliegue/perfiles/` |
| `GIRU_LLM_BASE_URL`, `GIRU_LLM_API_KEY`, `GIRU_LLM_MODELO` | Proveedor, clave y modelo del perfil `nube_api` |

En Windows, `iniciar_api.ps1` y `entorno.ps1` aplican `.env` por encima de las variables fijadas con `[Environment]::SetEnvironmentVariable(..., "User")`; las que no estén en `.env` se heredan. Para ver las definidas: `Get-ChildItem Env:GIRU_*`.

## grail.yaml

Campos que importan (el resto queda con el valor por defecto de GRAIL):

```yaml
llm:                                  # INDEXACIÓN
  endpoint: ollama
  model: qwen2.5-72b-ctx24k           # 72b con num_ctx 24576 (grafo/Modelfile-qwen72b-ctx24k)
  concurrent_requests: 3              # = OLLAMA_NUM_PARALLEL
  cache_enabled: false                # true mientras se indexa; false para servir y medir

embeddings:
  endpoint: ollama
  model: bge-m3                       # fijo: cambiarlo obliga a reindexar grafo y buscador
  max_batch_size: 16                  # evita el fallo de /v1/embeddings en el servidor

indexing:
  entity_types: [NORMA, CARGO, UNIDAD, ORGANO_COLEGIADO, PROCESO, PROGRAMA, BENEFICIO, SEDE, ESTAMENTO]
  relationship_types: [DEROGA, MODIFICA, COMPLEMENTA, REFERENCIA]   # + RELATED automático

community:
  community_level: all                # reportes en todos los niveles (antes solo 3 muy gruesos)

prompts:
  custom_paths: [./prompts]           # prompts en español: extracción, comunidades, respuesta

search:                               # CONSULTAS
  local_search_model: qwen2.5:32b     # el que redacta en local, cascade, document y agent
  global_search_model: qwen2.5:32b
  local_max_tokens: 20000             # presupuesto de contexto (medido: 10000 era el techo)
  local_text_unit_prop: 0.6
  response_max_tokens: 2000
```

Notas:

- **El modelo que responde es `search.local_search_model`, no `llm.model`.** `llm` solo gobierna la indexación.
- `local_max_tokens + response_max_tokens` debe caber en el contexto del modelo. Con Ollama, el 32b carga con 32.768 tokens por consulta; si se baja ese contexto, Ollama recorta en silencio y el modelo pierde la tabla de entidades.
- Los perfiles de `despliegue/perfiles/` se activan copiando sus `.yaml` a `grafo/`: GRAIL los combina con `grail.yaml` y cada archivo pisa su sección (`endpoints.yaml`, `llm.yaml`, `search.yaml`). Para volver a Ollama local basta con borrarlos.
- `${VARIABLE}` y `${VARIABLE:-valor}` se reemplazan con variables de entorno al cargar.

## Prompts (`grafo/prompts/`)

| Archivo | Se usa en | Cambiarlo implica |
|---|---|---|
| `entity_relation.py` | Extracción de entidades y vigencias (indexación) | Reindexar |
| `community_report.py` | Reportes de comunidad (indexación) | Reindexar, o regenerar solo los reportes |
| `local_search.py` | Respuesta del chatbot: identidad, reglas de vigencia y siglas, bloque `<citas>` | Reiniciar la API y revisar respuestas antes de pasar a producción |
