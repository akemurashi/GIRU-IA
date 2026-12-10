# GIRU-IA

Servicio de inteligencia artificial de **G.I.R.U.** (Gestión Inteligente de Reglamentos Universitarios, UTFSM). A partir de la normativa institucional (383 decretos, reglamentos y estatutos, de 1972 a 2026), construye un **grafo de conocimiento** con [GRAIL](https://github.com/CAMARA-CHILENA-INTELIGENCIA-ARTIFICIAL/GRAIL) y lo usa para tres cosas:

| Función | Qué entrega | Dónde |
|---|---|---|
| **Chatbot "Don Fede"** | Respuestas en lenguaje natural sobre la normativa, con citas literales verificadas contra el texto de los documentos | `POST /preguntar`, `POST /preguntar/stream` |
| **Buscador** | Los documentos más relevantes para una consulta, ordenados, sin redactar respuesta | `POST /buscar` |
| **Vigencias** | Qué norma deroga, modifica o complementa a cuál, con su evidencia, para la base de datos del sitio | `vigencias/postproceso.py` |

El backend de G.I.R.U. consume la API REST (FastAPI). Los modelos corren en Ollama (servidor propio con GPU) o en un proveedor compatible con la API de OpenAI.

---

## Contenido

1. [Conceptos de GRAIL](#1-conceptos-de-grail)
2. [Arquitectura](#2-arquitectura)
3. [Indexación: del corpus al grafo](#3-indexación-del-corpus-al-grafo)
4. [Cómo responde el chatbot](#4-cómo-responde-el-chatbot)
5. [Vigencias: extracción y post-proceso](#5-vigencias-extracción-y-post-proceso)
6. [La API](#6-la-api)
7. [Puesta en marcha](#7-puesta-en-marcha)
8. [Datos: índice y corpus](#8-datos-índice-y-corpus)
9. [Estructura del repositorio](#9-estructura-del-repositorio)
10. [Correcciones sobre GRAIL](#10-correcciones-sobre-grail)
11. [Documentación detallada](#11-documentación-detallada)

---

## 1. Conceptos de GRAIL

GRAIL (*Graph RAG with Advanced Integrations and Learning*) es un framework de código abierto de la Cámara Chilena de Inteligencia Artificial que convierte una carpeta de documentos en un grafo de conocimiento consultable. Este proyecto usa la versión **0.1.7**, en modo *knowledge base*.

| Concepto | Qué es | En GIRU-IA |
|---|---|---|
| **Documento** | Un archivo de `grafo/input/` | 383 archivos `.md` (PDF convertidos por OCR), uno por decreto o reglamento |
| **Trozo** (*text unit*) | Fragmento de un documento que el LLM lee de una vez | 1.321 trozos de hasta 2.000 tokens, **cada uno de un solo documento** |
| **Entidad** | Algo que el LLM reconoce en el texto, con tipo y descripción | 8.250 entidades de 15 tipos: `NORMA`, `CARGO`, `UNIDAD`, `ORGANO_COLEGIADO`, `PROCESO`, `PROGRAMA`, `BENEFICIO`, `SEDE`, `ESTAMENTO`, `DOCUMENTO`, `ASIGNATURA`, `INFRACCION`, `SANCION`, `PERSON`, `ORGANIZATION` |
| **Relación** | Vínculo entre dos entidades, con tipo y descripción | 16.009 relaciones. Entre normas, vocabulario cerrado: `DEROGA`, `MODIFICA`, `COMPLEMENTA`, `REFERENCIA`; el resto, `RELATED` |
| **Comunidad** | Grupo de entidades muy conectadas, detectado con el algoritmo de Leiden | 177 comunidades |
| **Reporte de comunidad** | Resumen que el LLM escribe de cada comunidad | 179 reportes, usados por el modo `global` |
| **Vectores** | Embeddings de las entidades para buscarlas por similitud | `bge-m3` en LanceDB (`grafo/lancedb`) |

Un fragmento real del grafo:

```mermaid
graph LR
    D383["DECRETO 383/2023<br/><i>NORMA</i><br/>Promulga el ROAS"]
    D497["DECRETO 497/2022<br/><i>NORMA</i>"]
    D039["DECRETO 039/2014<br/><i>NORMA</i>"]
    R["RECTOR<br/><i>CARGO</i>"]
    VRA["VICERRECTORÍA ACADÉMICA<br/><i>UNIDAD</i>"]
    CA["CONSEJO ACADÉMICO<br/><i>ORGANO_COLEGIADO</i>"]

    D383 -- DEROGA --> D497
    D383 -- DEROGA --> D039
    D383 -- RELATED --> VRA
    R -- RELATED --> D383
    VRA -- RELATED --> CA
```

### Modos de consulta

| Modo | Cómo busca | Cuándo conviene |
|---|---|---|
| `local` | Entidades más cercanas a la pregunta + sus relaciones + trozos asociados → LLM | Preguntas sobre algo concreto |
| **`cascade`** (el de producción) | Como `local`, más un "rescate" de trozos por BM25 y coseno para hechos que no quedaron como entidad | Uso general: es el más completo |
| `global` | Map-reduce sobre los reportes de comunidad | Preguntas panorámicas ("¿qué temas regula…?") |
| `document` | Restringe el contexto a un archivo | Preguntas sobre un documento elegido |
| `agent` | El LLM decide en un bucle qué modo usar | Preguntas compuestas; más lento |

---

## 2. Arquitectura

```mermaid
flowchart LR
    subgraph Cliente
        FE[Sitio G.I.R.U.] --> BE[Backend]
    end

    subgraph API["API GIRU-IA (api/, FastAPI :8000)"]
        P["/preguntar<br/>/preguntar/stream"]
        B["/buscar"]
        S["/sesiones"]
    end

    BE -- "HTTP + X-API-Key" --> P & B & S

    P --> G["GRAIL cascade<br/>grafo/output + grafo/lancedb"]
    P --> BU
    B --> BU["Buscador de artículos<br/>buscador/lancedb_buscador"]
    S --> SD[("sesiones_datos/<br/>un JSON por conversación")]

    G --> LLM["LLM que responde<br/>qwen2.5:32b (Ollama)<br/>o API de pago"]
    G & BU --> EMB["Embeddings bge-m3<br/>(Ollama)"]

    subgraph Offline["Indexación (offline)"]
        IN[("grafo/input/*.md")] --> IDX["indexacion/indexar.py<br/>GRAIL + correcciones"]
        IDX --> GO[("grafo/output<br/>grafo/lancedb")]
        IN --> IC["buscador/indexar_chunks.py"] --> BL[("buscador/lancedb_buscador")]
        GO --> VP["vigencias/postproceso.py"] --> VJ[("grafo/vigencias/*.json<br/>→ base de datos")]
    end
```

**¿Por qué dos índices?** El índice vectorial de GRAIL contiene **entidades**, no documentos: sirve para conectar información (chatbot), no para localizar documentos (buscador). Por eso `/buscar` usa un índice propio de artículos (un trozo por artículo, con título, sección y año), que además le da al chatbot texto citable con su ubicación.

**Modelos:** el grafo se indexa con `qwen2.5:72b` (mejor extracción) y las consultas se responden con `qwen2.5:32b` (más rápido y con mejores citas). Los embeddings son siempre `bge-m3`.

---

## 3. Indexación: del corpus al grafo

```mermaid
flowchart TB
    A[("grafo/input/<br/>383 .md")] --> T

    subgraph GIRU["indexacion/indexar.py: GRAIL v0.1.7 con correcciones en memoria"]
        T["giru_troceo<br/>trocea cada documento por separado<br/>y antepone [DOCUMENTO: DECRETO NNN/AAAA | archivo]"]
        T --> E["Extracción con LLM (qwen2.5-72b-ctx24k)<br/>prompt grafo/prompts/entity_relation.py<br/>entidades + relaciones de vocabulario cerrado"]
        E --> R["Resumen de descripciones"]
        R --> D["giru_dedup<br/>fusión de entidades duplicadas, corregida"]
        D --> L["Leiden: comunidades"]
        L --> C["Reportes de comunidad<br/>prompt grafo/prompts/community_report.py"]
        D --> V["Embeddings bge-m3"]
        E -.-> K["giru_tokens<br/>registro de tokens por llamada"]
    end

    C --> O[("grafo/output/runs/&lt;run&gt;/*.parquet")]
    V --> LB[("grafo/lancedb")]
    K --> TK[("grafo/tokens_indexacion.jsonl")]
    O --> VG["vigencias/postproceso.py"]
```

Las tres correcciones propias (detalle en [`docs/INDEXACION.md`](docs/INDEXACION.md)):

| Corrección | Problema de GRAIL v0.1.7 | Efecto medido |
|---|---|---|
| `giru_troceo` | Concatena todos los documentos antes de trocear: un trozo podía tener el final de un decreto y el comienzo de otro | Trozos que mezclan documentos: 304 de 1.125 (27 %) → **0 de 1.321** |
| `giru_dedup` | La fusión de duplicados podía borrar grupos enteros de entidades (caso VTR) y dejar relaciones apuntando a nombres inexistentes | Relaciones colgando: 668 → **0** |
| `giru_tokens` | Los tokens solo se registran al final de una corrida | Registro persistente, para proyectar costos de nube |

**Indexación final** (run `2026-12-05T01-05-12-37f8a`): 383 documentos, 1.321 trozos, 8.250 entidades, 16.009 relaciones, 177 comunidades, 1.150 minutos en una RTX PRO 6000 de 96 GB. Consumo: 17,3 M tokens de entrada y 4,5 M de salida.

Uso básico (desde `grafo/`):

```bash
python ../indexacion/indexar.py --revisar .    # revisa el troceo, sin LLM
python ../indexacion/indexar.py index .        # indexa (horas)
```

---

## 4. Cómo responde el chatbot

```mermaid
sequenceDiagram
    autonumber
    participant BE as Backend
    participant API as API GIRU-IA
    participant G as GRAIL (grafo)
    participant BU as Buscador (artículos)
    participant LLM as LLM (qwen2.5:32b)

    BE->>API: POST /preguntar {user_id, session_id, pregunta}
    API->>API: Historial de la sesión (+ expansión de siglas, opcional)
    API->>G: cascade: entidades y relaciones cercanas
    API->>BU: artículos relevantes (coseno + BM25)
    Note over API: Opción B: el contexto se llena con artículos.<br/>Bono a documentos que trajo el grafo y,<br/>entre versiones del mismo reglamento, preferencia por la vigente
    API->>LLM: prompt (grafo/prompts/local_search.py) + contexto
    LLM-->>API: respuesta + bloque <citas> con texto literal
    API->>API: giru_citas: cada cita debe existir literalmente<br/>en el texto entregado y en el documento
    API-->>BE: {respuesta, fuentes[documento, fragmento, seccion], tiempo_s}
```

- Las **citas son verificadas**: un `fragmento` con valor existe literalmente en el documento nombrado. Las que no se comprueban se descartan. En la evaluación final (141 preguntas): 139 citas verificadas, **0 citas falsas**.
- La cita es a nivel de **documento** (nombre de archivo), con el artículo como dato opcional (`seccion`). No hay número de página: el OCR no marca páginas.
- Si la IA no responde, el backend usa su búsqueda híbrida propia como respaldo.
- Tiempo típico: 10 a 30 s por respuesta (mediana 22 s); `/buscar`, menos de 1 s.

---

## 5. Vigencias: extracción y post-proceso

Las vigencias salen del **mismo grafo** del chatbot. No hay un modelo aparte: la extracción ocurre durante la indexación y un post-proceso la convierte en datos para la base de datos.

```mermaid
flowchart LR
    subgraph IDX["Durante la indexación"]
        M["Marcador del trozo<br/>[DOCUMENTO: DECRETO 069/2023 | …]"] --> P["Prompt entity_relation.py<br/>· normas como NORMA, 'DECRETO NNN/AAAA'<br/>· DEROGA / MODIFICA / COMPLEMENTA / REFERENCIA<br/>· el origen es el decreto del marcador"]
        P --> GR[("relationships.parquet<br/>dirección guardada en<br/>orden ALFABÉTICO")]
    end

    subgraph PP["vigencias/postproceso.py"]
        F["1. Subgrafo NORMA → NORMA<br/>DEROGA · MODIFICA · COMPLEMENTA<br/>sin leyes externas ni autorreferencias"]
        N["2. Normaliza nombres<br/>10-D-82 · D.R. 445/2021 → DECRETO NNN/AAAA"]
        D["3. Reconstruye la dirección<br/>año (alta) → verbo de la descripción (media)<br/>→ número (baja) → si no, a revisión"]
        T["4. Una fila por norma<br/>anio_fin, derogada_por,<br/>modificada_por, complementada_por"]
        F --> N --> D --> T
    end

    GR --> F
    T --> J1[("vigencias_relaciones.json")]
    T --> J2[("vigencias_normas.json")]
    T --> J3[("reporte_vigencias.txt")]
    J1 & J2 --> BD["Base de datos<br/>(línea de tiempo por documento)"]
```

**Por qué hace falta el post-proceso:** el parser de GRAIL guarda cada relación como `tuple(sorted((origen, destino)))`, es decir, en orden alfabético. La dirección que extrajo el modelo se pierde y hay que reconstruirla. Lo que no se puede determinar va al reporte para revisión manual; nunca se adivina.

Ejemplo de `vigencias_relaciones.json`:

```json
{
  "origen": "DECRETO 069/2023",
  "efecto": "DEROGA",
  "destino": "DECRETO 026/1999",
  "anio_origen": 2023,
  "anio_destino": 1999,
  "metodo_direccion": "anio",
  "confianza": "alta",
  "evidencia": "En su parte resolutiva: \"2º Este reglamento actualiza, reemplaza y deroga al Reglamento Fondo Institucional de Apoyo por Enfermedades Catastróficas o Fallecimiento, promulgado en Decreto de Rectoría N°026/99…\""
}
```

**Semántica acordada con la base de datos:**

- Solo `DEROGA` llena `anio_fin`. `MODIFICA` y `COMPLEMENTA` no terminan la vigencia.
- `anio_fin` nulo significa **"sin derogación conocida en el corpus"**, no "vigente": una norma puede haber sido derogada por un decreto que no está digitalizado.
- Cada relación trae `confianza` y `evidencia`; conviene guardarlas en la base y no descartarlas.

**Resultado del grafo final:** 216 relaciones entre 263 normas, 137 normas con `anio_fin`. Contra el Excel de Secretaría General, coincidencia exacta (par, tipo y dirección) de **65,9 %** sobre todo el Excel y **73,0 %** descontando las relaciones con documentos fuera del corpus (el grafo anterior: 61,0 % y 68,3 %).

Uso:

```bash
python vigencias/postproceso.py                    # run actual → grafo/vigencias/
python vigencias/postproceso.py --run <carpeta del run> --salida <carpeta>
```

---

## 6. La API

Base: `http://<host>:8000`. Documentación interactiva (OpenAPI) en `/docs`. Contrato completo en [`docs/CONTRATO_API.md`](docs/CONTRATO_API.md).

**Autenticación:** todas las rutas, salvo `/salud`, exigen la cabecera `X-API-Key: <GIRU_API_KEY>`. **Llave hacia la base de datos:** el campo `documento` (nombre del archivo `.md`), que no cambia al reindexar.

| Método y ruta | Para qué |
|---|---|
| `GET /salud` | Vida del proceso (sin clave) |
| `GET /diagnostico` | Qué grafo, modelos y configuración cargó la API, con conteos |
| `POST /cache/limpiar` | Vaciar los cachés tras cambiar el índice sin reiniciar |
| `POST /sesiones` | Crear una conversación |
| `GET /sesiones?user_id=` | Listar las conversaciones de un usuario |
| `GET /sesiones/{id}?user_id=` | Conversación con sus mensajes |
| `DELETE /sesiones/{id}?user_id=` | Borrar una conversación |
| `POST /preguntar` | Pregunta al chatbot; respuesta completa |
| `POST /preguntar/stream` | Lo mismo, en streaming (Server-Sent Events) |
| `POST /buscar` | Buscador de documentos, sin LLM |

```mermaid
sequenceDiagram
    participant BE as Backend
    participant API as API GIRU-IA
    BE->>API: POST /sesiones {user_id}
    API-->>BE: 201 {id, titulo: "Nueva conversacion", modo: "cascade"}
    BE->>API: POST /preguntar {user_id, session_id, pregunta}
    API-->>BE: {respuesta, fuentes, tiempo_s}
    BE->>API: POST /preguntar {…, pregunta de seguimiento}
    Note over API: responde con la memoria de la sesión
    API-->>BE: {respuesta, fuentes, tiempo_s}
```

### Ejemplos

```bash
CLAVE="la-clave-del-.env"

# Crear una sesión
curl -s -X POST http://localhost:8000/sesiones \
  -H "X-API-Key: $CLAVE" -H "Content-Type: application/json" \
  -d '{"user_id": "u123"}'

# Preguntar
curl -s -X POST http://localhost:8000/preguntar \
  -H "X-API-Key: $CLAVE" -H "Content-Type: application/json" \
  -d '{"user_id": "u123", "session_id": "<id>", "pregunta": "¿Qué es el VTR?"}'

# Buscar documentos
curl -s -X POST http://localhost:8000/buscar \
  -H "X-API-Key: $CLAVE" -H "Content-Type: application/json" \
  -d '{"consulta": "reglamento de votaciones", "k": 10}'
```

Respuesta de `/preguntar`:

```json
{
  "session_id": "…",
  "respuesta": "El VTR (Veces Tomado el Ramo) es …",
  "fuentes": [
    {"documento": "Riesgo-Academico-2024.md",
     "referencia": null,
     "fragmento": "texto literal del documento…",
     "seccion": "Artículo 3"}
  ],
  "respaldo": null,
  "modo": "cascade",
  "tiempo_s": 12.4,
  "llamadas_llm": 1
}
```

| Campo de `fuentes` | Regla para mostrarlo |
|---|---|
| orden | La primera es la principal; máximo 5 (`GIRU_MAX_FUENTES`). Vacía en saludos |
| `documento` | Llave hacia la base de datos (enlace al PDF, estado de vigencia) |
| `fragmento` con valor | Texto **literal** verificado: se puede mostrar entrecomillado como cita |
| `fragmento` = `null` | Documento candidato sin cita comprobada: **no** maquetarlo como cita textual |
| `seccion` | Artículo o sección, si se pudo ubicar |

`/preguntar/stream` envía eventos `fase` (progreso), `token` (texto según se escribe), `fin` (la respuesta completa, igual que `/preguntar`) y `error`. Mostrar la respuesta definitiva desde `fin`. Si hay un proxy delante, desactivar su buffer.

Errores: `400` (`modo: "document"` sin `documento`), `401` (clave), `404` (sesión inexistente o de otro usuario), `422` (cuerpo inválido), `502` (falló el grafo o el LLM). Usar un timeout de al menos 120 s; la API atiende 3 preguntas en paralelo y encola las demás.

---

## 7. Puesta en marcha

Requisitos: **Python 3.12**, Ollama con `bge-m3` (y `qwen2.5:32b` si el LLM es local) y el [paquete de datos](#8-datos-índice-y-corpus).

**Linux:**

```bash
git clone https://github.com/akemurashi/GIRU-IA.git giru-ia && cd giru-ia
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
unzip /ruta/indice_GIRU-IA_<run>.zip -d .     # grafo/output, grafo/lancedb, buscador/lancedb_buscador…
cp .env.ejemplo .env                          # completar GIRU_API_KEY
ollama pull bge-m3 && ollama pull qwen2.5:32b
python run_api.py --check                     # dependencias, GRAIL y API cargan
python run_api.py                             # http://localhost:8000/docs
```

**Windows (servidor de la universidad):**

```powershell
git clone https://github.com/akemurashi/GIRU-IA.git C:\Users\investigadores\giru-ia
cd C:\Users\investigadores\giru-ia
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Expand-Archive C:\ruta\indice_GIRU-IA_<run>.zip -DestinationPath .
Copy-Item .env.ejemplo .env                   # completar GIRU_API_KEY
powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1 -Check
powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1
```

Si Smart App Control bloquea el `python.exe` del entorno, lanzar con el Python oficial firmado y las librerías del entorno: `iniciar_api.ps1 -Python "py -3.12" -SitePackages "C:\Users\investigadores\giru-ia\.venv\Lib\site-packages"`. Los lanzadores `run_api.py` e `indexar.py` además evitan los módulos que App Control bloquea. Detalle en [`docs/OPERACION.md`](docs/OPERACION.md).

| Escenario | LLM | Embeddings | Guía |
|---|---|---|---|
| A. Servidor Windows con GPU (actual) | Ollama local | Ollama local | [DESPLIEGUE → A](docs/DESPLIEGUE.md#a-servidor-windows-con-gpu-y-ollama-escenario-actual) |
| B. Servidor Linux con GPU (systemd) | Ollama local | Ollama local | [DESPLIEGUE → B](docs/DESPLIEGUE.md#b-servidor-linux-con-gpu) |
| C. Nube sin GPU, LLM por API de pago (Docker) | API compatible con OpenAI | Ollama en CPU | [DESPLIEGUE → C](docs/DESPLIEGUE.md#c-nube-sin-gpu-con-llm-por-api-de-pago) |
| D. Amazon Bedrock | Bedrock | Ollama en CPU | [DESPLIEGUE → D](docs/DESPLIEGUE.md#d-amazon-bedrock) |

Verificación después de levantar:

```bash
curl http://localhost:8000/salud                                # {"estado":"ok"}
curl -H "X-API-Key: $CLAVE" http://localhost:8000/diagnostico   # conteos = INDICE.json del paquete
```

Configuración: todas las variables están comentadas en [`.env.ejemplo`](.env.ejemplo) y explicadas en [`docs/CONFIGURACION.md`](docs/CONFIGURACION.md). Las de producción: `GIRU_CONTEXTO_CHUNKS=1`, `GIRU_PREFERIR_VIGENTE=1`, `GIRU_CONCURRENCIA=3`, `GIRU_MAX_FUENTES=5`, `GIRU_MODO=cascade`.

---

## 8. Datos: índice y corpus

El repositorio trae **solo código y configuración**. Los datos no van en git, por tres razones: contienen el texto completo de los documentos (el repositorio es público), pesan cientos de megabytes (GitHub rechaza archivos de más de 100 MB) y cambian con cada indexación.

| Datos | Ruta | Tamaño aprox. | Se obtiene |
|---|---|---|---|
| Grafo de GRAIL | `grafo/output/`, `grafo/lancedb/`, `grafo/mapping.json` | 120 MB | Paquete de datos |
| Índice del buscador | `buscador/lancedb_buscador/` | 80 MB | Paquete de datos |
| Vigencias | `grafo/vigencias/` | < 1 MB | Paquete de datos o `vigencias/postproceso.py` |
| Corpus | `grafo/input/` | 9 MB | Paquete de datos (`--con-corpus`) |
| Conversaciones | `sesiones_datos/` | variable | **Nunca se comparten**: datos de usuarios |

**Cómo se entrega:** como un `.zip` generado con `indexacion/empaquetar_indice.py`, compartido por un canal privado (OneDrive o Google Drive institucional, o un bucket privado), nunca como *release* de GitHub (sería público).

```powershell
# en el servidor, desde la carpeta de la instalación
. .\entorno.ps1
verificar                                   # debe terminar en "Verificación OK"
empaquetar --con-corpus --salida C:\Users\investigadores\indice_GIRU-IA_2026-12-05.zip
```

El paquete trae `INDICE.json` con el run, los modelos, los conteos y el **sha256 de cada archivo**, para comprobar que llegó completo. Se descomprime en la raíz del repo y deja todo en su lugar:

```
giru-ia/
├── grafo/output/current.json, grafo/output/runs/<run>/   grafo de GRAIL
├── grafo/lancedb/                                       vectores de entidades
├── grafo/mapping.json
├── grafo/vigencias/                                     relaciones de vigencia
├── grafo/input/                                         corpus (.md)
├── buscador/lancedb_buscador/                           índice de artículos
└── INDICE.json                                          manifiesto con sha256
```

---

## 9. Estructura del repositorio

```
giru-ia/
├── run_api.py                 Lanzador de la API (--check verifica el entorno)
├── requirements.txt           GRAIL fijado en 0.1.7; numpy < 2
├── .env.ejemplo               Variables de entorno, comentadas
├── api/                       API FastAPI
│   ├── main.py                  Endpoints
│   ├── stream.py                /preguntar/stream (SSE)
│   ├── esquemas.py              Modelos de entrada y salida
│   ├── sesiones.py              Conversaciones (un JSON por sesión)
│   ├── grail_svc.py             Capa sobre GRAIL: carga, consultas, diagnóstico
│   ├── giru_cache.py            Caché de artefactos y embeddings del grafo
│   ├── giru_recuperacion.py     Ajustes del modo cascade
│   ├── giru_contexto.py         Opción B: contexto con artículos, preferencia por la versión vigente
│   ├── giru_citas.py            Verificación literal de citas
│   ├── giru_consulta.py         Expansión de siglas (glosario_siglas.json)
│   ├── giru_identidad.py        Asistente "Don Fede"
│   ├── giru_atribucion.py       Respaldo por afirmación (opcional, apagado)
│   ├── familias_versiones.json  Grupos de versiones del mismo reglamento
│   └── glosario_siglas.json     Siglas institucionales
├── buscador/                  Índice de artículos para /buscar
│   ├── indexar_chunks.py        Corta por artículo y embebe con bge-m3
│   └── busqueda.py              Búsqueda coseno + BM25 agrupada por documento
├── grafo/                     Proyecto GRAIL
│   ├── grail.yaml               Modelos, tipos de entidad, vocabulario de relaciones, búsqueda
│   ├── Modelfile-qwen72b-ctx24k Modelo de indexación con contexto de 24k
│   ├── identificadores.csv      Identificador manual de los archivos sin número de decreto
│   └── prompts/                 Prompts en español: extracción, reportes, respuesta
├── indexacion/                Indexación con correcciones
│   ├── indexar.py               Reemplaza a "grail" en la línea de comandos
│   ├── giru_troceo.py           Troceo por documento + marcador
│   ├── giru_dedup.py            Fusión de duplicados corregida
│   ├── giru_tokens.py           Registro de tokens
│   ├── resumir_tokens.py        Tokens por etapa (costos)
│   ├── familias_versiones.py    Genera api/familias_versiones.json
│   ├── reparar_vectores.py      Repara los vectores de entidades sin reindexar
│   └── empaquetar_indice.py     Verifica y empaqueta los datos
├── vigencias/
│   └── postproceso.py           Grafo → relaciones de vigencia
├── despliegue/                Dockerfile, Compose, systemd, scripts de Windows, perfiles de modelo
└── docs/                      Documentación detallada
```

---

## 10. Correcciones sobre GRAIL

El proyecto **no modifica la librería instalada**: corrige funciones en memoria al arrancar la API o al indexar. Por eso GRAIL está fijado en `0.1.7`; antes de actualizarlo, revisar la tabla de parches de [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md#parches-sobre-grail).

| Módulo | Qué corrige |
|---|---|
| `indexacion/giru_troceo.py` | Trozos que mezclaban documentos |
| `indexacion/giru_dedup.py` | Entidades borradas y relaciones colgando en la fusión de duplicados |
| `api/giru_cache.py` | GRAIL relee los parquet y re-embebe los trozos en cada consulta (5 consultas simultáneas: 189 s → 36 s) |
| `api/giru_recuperacion.py` | Parámetros del rescate de trozos de cascade no configurables |
| `api/giru_contexto.py` | Contexto con artículos citables en vez de trozos de 2.000 tokens |
| `api/giru_identidad.py` | Nombre del asistente |
| `run_api.py`, `indexacion/indexar.py` | Windows App Control bloquea `pyexpat` (vía graspologic → matplotlib) |

Comportamiento de GRAIL que conviene conocer: la **dirección de las relaciones se guarda en orden alfabético** (ver sección 5), los ids de trozo son aleatorios en cada indexación (nunca usarlos como llave) y, si el contexto pedido no cabe en el del modelo, Ollama recorta en silencio.

---

## 11. Documentación detallada

| Documento | Para qué |
|---|---|
| [`docs/DESPLIEGUE.md`](docs/DESPLIEGUE.md) | Instalar y levantar el servicio en cada escenario (Windows, Linux, Docker, nube, Bedrock) |
| [`docs/CONFIGURACION.md`](docs/CONFIGURACION.md) | Todas las variables de entorno y los campos de `grail.yaml` |
| [`docs/INDEXACION.md`](docs/INDEXACION.md) | Generar, verificar, extraer vigencias, empaquetar y cargar el índice |
| [`docs/CONTRATO_API.md`](docs/CONTRATO_API.md) | Endpoints, formatos y reglas para el backend y el frontend |
| [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md) | Cómo funciona, decisiones, resultados medidos y parches sobre GRAIL |
| [`docs/OPERACION.md`](docs/OPERACION.md) | Verificación, tareas habituales, problemas conocidos y pendientes |

## Avisos

- **Repositorio público:** nunca subir `.env`, claves, `sesiones_datos/` (conversaciones de usuarios), el corpus ni el índice. El `.gitignore` ya los excluye.
- **GRAIL fijado en 0.1.7** por los parches en memoria.
- **Vigencias:** `anio_fin` nulo no significa vigente. La entrega a la base de datos se revisa a mano antes de cargarla.
