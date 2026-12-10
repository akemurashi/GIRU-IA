# Operación

## Verificación después de levantar

```bash
curl http://localhost:8000/salud                                   # {"estado":"ok"}
curl -H "X-API-Key: $GIRU_API_KEY" http://localhost:8000/diagnostico
```

En `/diagnostico`:

- `conteos`: los mismos que `INDICE.json` del paquete del índice.
- `modelo_generacion`: el LLM que responde (`qwen2.5:32b`, o el del proveedor).
- `contexto_chunks.activado: true` y `preferir_vigente: true` (configuración de producción).
- `buscador.chunks` cerca de 7.768.
- `asistente: "Don Fede"`.

Prueba funcional mínima:

1. "¿Qué es el VTR?" → Veces Tomado el Ramo, con cita a `Riesgo-Academico-2024.md`.
2. "¿Qué decretos deroga el 383/2023?" → la lista de derogaciones del decreto.
3. `/buscar` con "reglamento de votaciones" → los decretos de votaciones primero.

## Tareas habituales

| Tarea | Cómo |
|---|---|
| Reiniciar | Windows: cerrar la ventana o detener la tarea o el servicio y volver a lanzar `iniciar_api.ps1`. Linux: `systemctl restart giru-ia`. Docker: `docker compose ... restart api` |
| Cambiar una variable | Editar `.env` y reiniciar (las variables se leen solo al arrancar) |
| Cambiar el índice | [INDEXACION.md → Pasar a producción](INDEXACION.md#9-pasar-a-producción). Si no se reinicia: `POST /cache/limpiar` |
| Cambiar el prompt de respuesta | Editar `grafo/prompts/local_search.py`, reiniciar y revisar respuestas ([DESPLIEGUE.md](DESPLIEGUE.md#validar-un-modelo-nuevo)) |
| Cambiar el modelo que responde | `search.local_search_model` en `grail.yaml` (o el perfil de nube), reiniciar y comparar ([DESPLIEGUE.md](DESPLIEGUE.md#validar-un-modelo-nuevo)) |
| Respaldar | `sesiones_datos/` (conversaciones de usuarios) y `.env`. El índice se puede regenerar, pero conviene guardar el `.zip` |
| Regenerar vigencias | `python vigencias/postproceso.py` (Windows: `vigencias`) tras cada indexación |
| Agregar documentos | [INDEXACION.md → Agregar o cambiar documentos](INDEXACION.md#agregar-o-cambiar-documentos) |

## Problemas conocidos

| Síntoma | Causa | Solución |
|---|---|---|
| `Una directiva de Control de aplicaciones bloqueó este archivo` al lanzar Python | Smart App Control bloquea el `python.exe` del entorno (sin firma) | Usar `py -3.12` (Python oficial firmado) con `-SitePackages` en `iniciar_api.ps1` |
| `ImportError` de `pyexpat` o `_sqlite3` | App Control bloquea esos módulos | Lanzar siempre con `run_api.py` o `indexar.py`, que los sustituyen. Las sesiones ya usan JSON, no SQLite |
| Indexación: `connection refused` en `/v1/embeddings` | La ruta compatible con OpenAI de Ollama falló en este servidor | Prueba previa en [INDEXACION.md](INDEXACION.md#2-comprobaciones-previas); `max_batch_size: 16` |
| Consulta: `There is no vector column in the data` | Los embeddings de entidades fallaron al indexar | `indexacion/reparar_vectores.py`, minutos, sin reindexar |
| `UnicodeEncodeError ... cp1252` al redirigir la salida | Consola de Windows | `$env:PYTHONIOENCODING="utf-8"; $env:PYTHONUTF8="1"` (los lanzadores ya lo hacen) |
| Acentos corruptos en scripts `.ps1` | PowerShell 5.1 lee como ANSI los `.ps1` sin BOM | Guardar como "UTF-8 con BOM" |
| Una variable `GIRU_*` "no toma" | Fijada con `$env:` en otra ventana, o heredada de una variable de usuario que no está en `.env` | Ponerla en `.env`; revisar con `Get-ChildItem Env:GIRU_*` y reiniciar desde una ventana nueva |
| La primera consulta tarda ~40 s | Carga del grafo y embebido del corpus | Normal tras reiniciar; el precalentamiento lo absorbe. En CPU, usar `GIRU_CACHE_EMB_DIR` |
| La API responde con datos del índice viejo | Cachés en memoria | Reiniciar o `POST /cache/limpiar` |
| Respuestas que parecen salir del caché (todas en ~4 s) | `llm.cache_enabled: true` | Ponerlo en `false` y reiniciar |
| `502 Error consultando el grafo` | Ollama caído, el modelo no está descargado, o falló el proveedor | `ollama ps` y `ollama list`; revisar la clave y el modelo del proveedor |
| El streaming llega todo junto al final | Buffer del proxy | `proxy_buffering off` (ver [DESPLIEGUE.md](DESPLIEGUE.md#red-y-proxy-inverso)) |
| Archivo de 0 bytes tras copiarlo desde OneDrive | Archivo no sincronizado (solo en la nube) | Abrirlo o "Mantener siempre en este dispositivo" antes de copiar |
| Un `.py` copiado no ejecuta | Marca de archivo descargado | `Unblock-File .\archivo.py` |

## Pendientes conocidos

- `api/familias_versiones.json` (versiones del mismo reglamento) se calculó sobre una versión anterior del corpus y es el que se midió en producción. Se regenera con `indexacion/familias_versiones.py`; medir antes de reemplazarlo.
- La entrega a la base de datos por documento (`estado_documentos.json`, `trazabilidad_documentos.json`) se arma a partir de `grafo/vigencias/` con revisión manual; no está automatizada en el repo.
- Si la recuperación solo trae trozos de una norma derogada, el chatbot puede presentarla como vigente aunque el grafo sepa qué decreto la derogó (caso 069/2023 que deroga a 026/1999). Mejora propuesta: cruzar las fuentes con `grafo/vigencias/vigencias_relaciones.json` antes de responder.
- Medir los tokens por consulta y la calidad del modelo candidato antes de pasar a una API de pago.
