# Despliegue

Este documento explica cómo instalar y levantar la API de GIRU-IA en cada escenario. Todos comparten la misma base:

1. El **código** (este repositorio).
2. El **índice** (paquete `indice_GIRU-IA_<run>.zip`, ver [INDEXACION.md](INDEXACION.md)), descomprimido en la raíz del repo.
3. Un servidor **Ollama** con el modelo de embeddings **`bge-m3`**. Es obligatorio en todos los escenarios: el índice se construyó con esos vectores (1024 dimensiones) y cambiar de modelo de embeddings obliga a reindexar el grafo y el buscador.
4. Un **LLM** para redactar las respuestas: local en Ollama (`qwen2.5:32b`) o por API de pago.
5. Un archivo **`.env`** con la configuración (copiar `.env.ejemplo`).

## Elegir escenario

| | LLM | Embeddings | Hardware | Costo variable | Sección |
|---|---|---|---|---|---|
| **A. Servidor de la universidad (actual)** | Ollama local | Ollama local | GPU ≥ 48 GB (hoy RTX PRO 6000, 96 GB) | Ninguno | [A](#a-servidor-windows-con-gpu-y-ollama-escenario-actual) |
| **B. Servidor Linux propio** | Ollama local | Ollama local | GPU ≥ 48 GB | Ninguno | [B](#b-servidor-linux-con-gpu) |
| **C. Nube sin GPU, LLM por API** | API de pago (tokens) | Ollama en CPU | 2 vCPU / 8 GB | Por token | [C](#c-nube-sin-gpu-con-llm-por-api-de-pago) |
| **D. Amazon Bedrock** | Bedrock (tokens) | Ollama en CPU | 2 vCPU / 8 GB | Por token | [D](#d-amazon-bedrock) |

Notas para elegir:

- El LLM en CPU **no** es viable: cada respuesta lee unos 20.000 tokens de contexto. Sin GPU, el LLM tiene que ir por API.
- `bge-m3` sí corre bien en CPU (unos 1,2 GB). Solo el primer arranque es lento, porque embebe el corpus; con `GIRU_CACHE_EMB_DIR` se hace una sola vez.
- La evaluación económica (S0 local, S1 API de pago + Fargate, S3 Bedrock + Fargate) está en el documento de evaluación económica del proyecto. El 11-11-2026 se descartó la GPU propia en AWS.
- Cambiar el modelo que redacta cambia la calidad de las respuestas y de las citas: **medir antes de pasar a producción** (sección [Validar un modelo nuevo](#validar-un-modelo-nuevo)).

---

## Pasos comunes

### 1. Código y dependencias

```bash
git clone https://github.com/akemurashi/GIRU-IA.git giru-ia
cd giru-ia
python3.12 -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

`requirements.txt` instala GRAIL fijado en `v0.1.7` desde PyPI (idéntico al tag de GitHub). Usar Python 3.12: es la versión probada, y con 3.13 algunas dependencias no traen binarios compatibles.

### 2. Índice

```bash
unzip indice_GIRU-IA_<run>.zip -d .
```

Deja:

```
grafo/output/current.json, grafo/output/runs/<run>/...   grafo de GRAIL
grafo/lancedb/                                          vectores de entidades
grafo/mapping.json
buscador/lancedb_buscador/                              índice de artículos
INDICE.json                                             qué run es, conteos y sha256
```

Con `--con-corpus` el paquete trae además el corpus (`grafo/input/`) y siempre trae las vigencias (`grafo/vigencias/`). La API responde sin el corpus; hace falta para reindexar, regenerar el buscador o las familias de versiones.

### 3. Configuración

```bash
cp .env.ejemplo .env
```

Como mínimo, fijar `GIRU_API_KEY` (la misma que use el backend en la cabecera `X-API-Key`). Si `GIRU_API_KEY` queda vacía, la API **no pide clave**: solo aceptable en una red cerrada de pruebas. El detalle de cada variable está en [CONFIGURACION.md](CONFIGURACION.md).

### 4. Verificar y levantar

```bash
python run_api.py --check        # dependencias + que GRAIL y la API cargan
python run_api.py                # 0.0.0.0:8000
```

Tras levantar:

```bash
curl http://localhost:8000/salud
curl -H "X-API-Key: $GIRU_API_KEY" http://localhost:8000/diagnostico
```

En `/diagnostico` revisar: `conteos` distintos de cero, `modelo_generacion` y `modelo_embeddings` correctos, `contexto_chunks.activado: true` y `buscador.chunks` cercano a 7.768. La documentación interactiva queda en `http://<host>:8000/docs`.

El primer arranque **precalienta**: carga el grafo y hace una consulta de prueba (unos 40 s con GPU; varios minutos en CPU la primera vez). Mientras tanto `/salud` responde, pero las consultas esperan.

---

## A. Servidor Windows con GPU y Ollama (escenario actual)

Servidor: Windows 11, RTX PRO 6000 Blackwell (96 GB), Ollama instalado como aplicación.

### Modelos de Ollama

```powershell
ollama pull bge-m3
ollama pull qwen2.5:32b                                       # responde las consultas
# Solo para reindexar:
ollama pull qwen2.5:72b
ollama create qwen2.5-72b-ctx24k -f grafo\Modelfile-qwen72b-ctx24k
```

Variables de sistema de Ollama (Configuración de Windows → Variables de entorno; luego cerrar y abrir Ollama desde la bandeja):

| Variable | Valor | Por qué |
|---|---|---|
| `OLLAMA_NUM_PARALLEL` | `3` | Igual a `GIRU_CONCURRENCIA`. Medido: 3 da la menor espera promedio por usuario |
| `OLLAMA_KEEP_ALIVE` | `24h` | Evita que el modelo se descargue entre consultas |

No definir `OLLAMA_CONTEXT_LENGTH`: la versión instalada dimensiona el contexto según la VRAM (32.768 por consulta para el 32b).

### Python y Smart App Control

El servidor bloquea el `python.exe` de los entornos creados con `uv` (sin firma). Lo que funciona es el **Python 3.12 oficial firmado** (`py -3.12`) con las librerías del entorno en `PYTHONPATH`:

En el servidor actual las librerías **ya están instaladas** en `C:\Users\investigadores\dev\.venv` (GRAIL 0.1.7, FastAPI, LanceDB): basta con apuntar a ellas. En una máquina nueva, instalarlas con el Python firmado:

```powershell
py -3.12 -m pip install --target C:\ruta\site-packages -r requirements.txt
```

`despliegue\iniciar_api.ps1` lee `.env`, usa el intérprete indicado y agrega las librerías a `PYTHONPATH`:

```powershell
cd C:\Users\investigadores\giru-ia
$sp = "C:\Users\investigadores\dev\.venv\Lib\site-packages"
powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1 -Python "py -3.12" -SitePackages $sp -Check
powershell -ExecutionPolicy Bypass -File despliegue\iniciar_api.ps1 -Python "py -3.12" -SitePackages $sp
```

Si un `.py` aparece bloqueado tras copiarlo desde otra máquina: `Unblock-File .\archivo.py`.

### Instancia independiente

`despliegue\preparar_carpeta.ps1` arma una instalación completa y aislada (código, corpus, librerías, buscador, `.env` y puerto propios) en una carpeta nueva, sin tocar las demás versiones. Es la forma recomendada de indexar y probar antes de pasar a producción: ver [INDEXACION.md, paso 0](INDEXACION.md#0-armar-la-instancia).

### Migrar desde la carpeta `dev` actual

Hoy la API corre desde `dev\giru_full_72b_v2\api` y monta `dev\GIRU_IA_72b` y `dev\buscador`. Hay dos formas de pasar al repo:

- **Usar el repo con el índice nuevo** (recomendado): descomprimir el paquete en la raíz del repo y no definir `GIRU_PROYECTO` ni `GIRU_BUSCADOR`.
- **Usar la instancia de la indexación final** (`C:\Users\investigadores\GIRU_final`, que hoy corre en el puerto 8001): seguir [INDEXACION.md, paso 10](INDEXACION.md#10-pasar-a-producción).
- **Usar el repo con el índice que ya está en `dev`**: en `.env`, `GIRU_PROYECTO=C:\Users\investigadores\dev\GIRU_IA_72b` y `GIRU_BUSCADOR=C:\Users\investigadores\dev\buscador`.

Con `iniciar_api.ps1`, los valores de `.env` mandan sobre las variables fijadas antes con `[Environment]::SetEnvironmentVariable(..., "User")`, y el script avisa cuando pisa una distinta. Las variables de usuario que no estén en `.env` se siguen heredando: revisarlas con `Get-ChildItem Env:GIRU_*`.

### Dejarlo como servicio

Ambas opciones requieren cuenta de administrador:

- **Programador de tareas:** tarea "Al iniciar el sistema", acción `powershell.exe -ExecutionPolicy Bypass -File C:\Users\investigadores\giru-ia\despliegue\iniciar_api.ps1 -Python "py -3.12" -SitePackages C:\Users\investigadores\dev\.venv\Lib\site-packages`, "Ejecutar tanto si el usuario inició sesión como si no".
- **NSSM** (`nssm install GIRU-IA`), con el mismo comando.

Abrir el puerto 8000 en el firewall solo para la IP del backend o la VPN:

```powershell
New-NetFirewallRule -DisplayName "GIRU-IA 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -RemoteAddress <IP-del-backend> -Action Allow
```

---

## B. Servidor Linux con GPU

```bash
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl edit ollama      # [Service] Environment="OLLAMA_NUM_PARALLEL=3" Environment="OLLAMA_KEEP_ALIVE=24h"
ollama pull bge-m3 && ollama pull qwen2.5:32b
```

Luego los [pasos comunes](#pasos-comunes) en `/opt/giru-ia` y el servicio:

```bash
sudo useradd -r -s /usr/sbin/nologin giru && sudo chown -R giru /opt/giru-ia
sudo cp despliegue/giru-ia.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now giru-ia
journalctl -u giru-ia -f
```

**Con Docker:** `despliegue/docker-compose.yml` levanta Ollama y la API. Para usar la GPU, descomentar el bloque `deploy` del servicio `ollama` (requiere NVIDIA Container Toolkit) y pedir también el LLM:

```bash
cp .env.ejemplo .env      # completar
echo "GIRU_MODELOS_EXTRA=qwen2.5:32b" >> .env
docker compose -f despliegue/docker-compose.yml --env-file .env up -d --build
docker compose -f despliegue/docker-compose.yml logs -f api
```

---

## C. Nube sin GPU con LLM por API de pago

El LLM se consume por API (cualquier proveedor compatible con el protocolo de OpenAI) y Ollama queda solo para `bge-m3`, en CPU. GRAIL no tiene código específico por proveedor: un proveedor es una `base_url` y una variable con la clave.

### 1. Activar el perfil

```bash
cp despliegue/perfiles/nube_api/*.yaml grafo/
```

GRAIL combina esos archivos con `grafo/grail.yaml` (cada uno pisa su sección):

| Archivo | Qué cambia |
|---|---|
| `endpoints.yaml` | Registra `llm_nube` (lee `GIRU_LLM_BASE_URL` y la clave de `GIRU_LLM_API_KEY`) y apunta `ollama` a `GIRU_OLLAMA_V1` |
| `search.yaml` | Las consultas usan `llm_nube` con el modelo `GIRU_LLM_MODELO` |
| `llm.yaml` | La indexación también (solo importa si se reindexa en la nube) |

### 2. Variables

```dotenv
GIRU_LLM_BASE_URL=https://api.<proveedor>/v1
GIRU_LLM_API_KEY=<clave>
GIRU_LLM_MODELO=<id del modelo en ese proveedor>
GIRU_OLLAMA=http://localhost:11434
GIRU_OLLAMA_V1=http://localhost:11434/v1
GIRU_CACHE_EMB_DIR=/datos/cache_emb
GIRU_CONCURRENCIA=5
```

- `GIRU_CONCURRENCIA` ya no depende de la GPU sino del límite de solicitudes del proveedor; 5 cubre el requisito de 5 preguntas simultáneas.
- `GIRU_CACHE_EMB_DIR` guarda en disco los vectores del corpus que calcula el primer arranque; los siguientes los leen en segundos. Debe apuntar a almacenamiento persistente.
- Mantener apagados `GIRU_EXPANSION` y `GIRU_ATRIBUCION`: llaman a Ollama directamente para generar texto y en este escenario Ollama no tiene LLM.

### 3. Contenedores

`despliegue/docker-compose.yml` sirve tal cual (Ollama en CPU solo descarga `bge-m3`):

```bash
docker compose -f despliegue/docker-compose.yml --env-file .env up -d --build
```

Para un servicio sin volúmenes (AWS Fargate, Cloud Run), descomprimir el índice en el repo **antes** de construir: `despliegue/Dockerfile` copia `grafo/` y `buscador/` dentro de la imagen. La tarea necesita dos contenedores, la API y `ollama/ollama` con `bge-m3`, y `GIRU_OLLAMA` apuntando a este último. Tamaño de referencia: 2 vCPU / 8 GB, pendiente de validar con DevOps. Las sesiones del chatbot (`GIRU_SESIONES`) deben ir a un volumen persistente (EFS) o se pierden en cada despliegue.

El precalentamiento hace una consulta real al arrancar, así que cada reinicio consume los tokens de una pregunta. Se puede apagar con `GIRU_CALENTAR=0`; en ese caso la primera pregunta de un usuario será lenta.

---

## D. Amazon Bedrock

Es el escenario C con Bedrock como proveedor. Bedrock expone la API de Chat Completions compatible con OpenAI y acepta autenticación con clave de API de Bedrock:

```dotenv
GIRU_LLM_BASE_URL=https://bedrock-mantle.us-east-1.api.aws/v1
GIRU_LLM_API_KEY=<clave de API de Bedrock>
GIRU_LLM_MODELO=<id del modelo en Bedrock>
```

- La alternativa `https://bedrock-runtime.<región>.amazonaws.com/openai/v1` también funciona con clave de API.
- Habilitar el modelo en la consola de Bedrock y confirmar su id exacto y su disponibilidad en la región elegida antes de configurarlo.
- Los embeddings siguen en Ollama (`bge-m3`), igual que en C.

Referencia: [Bedrock, Chat Completions API](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-chat-completions-mantle.html).

---

## Ollama en otra máquina

Si el LLM y los embeddings siguen en Ollama, pero en otro servidor:

```bash
cp despliegue/perfiles/ollama_remoto/endpoints.yaml grafo/
```

```dotenv
GIRU_OLLAMA=http://<servidor-ollama>:11434
GIRU_OLLAMA_V1=http://<servidor-ollama>:11434/v1
```

`GIRU_OLLAMA` la usa la API para los embeddings del buscador y `GIRU_OLLAMA_V1` la usa GRAIL; tienen que apuntar al mismo servidor. En ese servidor, Ollama debe escuchar en la red (`OLLAMA_HOST=0.0.0.0`) y el puerto 11434 solo debe abrirse hacia la API.

---

## Red y proxy inverso

- **Autenticación:** todas las rutas salvo `/salud` exigen `X-API-Key` cuando `GIRU_API_KEY` está definida.
- **CORS:** `GIRU_CORS` con la URL del backend (por defecto `*`).
- **Timeouts del backend:** al menos 120 s para `/preguntar`. Lo normal es de 10 a 30 s, pero con varias preguntas en cola puede tardar más.
- **Streaming (`/preguntar/stream`):** si hay nginx u otro proxy delante, desactivar el buffer o los eventos llegan todos juntos al final:

```nginx
location /preguntar/stream {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_read_timeout 300s;
}
```

- **HTTPS:** la API no termina TLS. Ponerla detrás de un proxy o un balanceador con certificado, o dentro de la VPN.

---

## Validar un modelo nuevo

Antes de cambiar el LLM en producción (otro tamaño, otro proveedor), comparar las respuestas con las de la configuración actual. El proyecto usó un conjunto de 141 preguntas congeladas y scripts de comparación; ese kit de medición no forma parte de este repo y lo conserva el equipo de IA. Criterios mínimos usados: **cero citas falsas** y una tasa de "documento correcto o de la misma familia como primera fuente" no menor que la de referencia (103 de 141 con qwen2.5:32b, la opción B y el grafo final).

Durante cualquier medición, `llm.cache_enabled` debe estar en `false`; si no, las respuestas salen del caché y no se mide nada.
