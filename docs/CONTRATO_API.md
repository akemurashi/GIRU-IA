# Contrato de la API

Base: `http://<host>:8000`. Documentación interactiva en `/docs` (OpenAPI generado por FastAPI).

**Autenticación:** todas las rutas, salvo `/salud`, exigen la cabecera `X-API-Key: <GIRU_API_KEY>` cuando la clave está configurada. Si falta o no coincide, la respuesta es `401`.

**Llave hacia la base de datos:** el campo `documento` (nombre de archivo del `.md`, por ejemplo `383.2023 DECRETO - Promulga ROAS.md`). Es la única referencia estable entre la IA y la base de datos; no cambia al reindexar.

## Resumen

| Método y ruta | Para qué |
|---|---|
| `GET /salud` | Vida del proceso (sin clave) |
| `GET /diagnostico` | Qué grafo, modelos y configuración cargó la API |
| `POST /cache/limpiar` | Vaciar los cachés tras cambiar el índice sin reiniciar |
| `POST /sesiones` | Crear una conversación |
| `GET /sesiones?user_id=` | Listar las conversaciones de un usuario |
| `GET /sesiones/{id}?user_id=` | Conversación con sus mensajes |
| `DELETE /sesiones/{id}?user_id=` | Borrar una conversación |
| `POST /preguntar` | Pregunta al chatbot, respuesta completa |
| `POST /preguntar/stream` | Lo mismo, en streaming (SSE) |
| `POST /buscar` | Buscador de documentos, sin LLM |

## Sesiones

El chatbot tiene memoria por sesión: cada pregunta se responde con los mensajes previos de esa sesión como contexto.

```http
POST /sesiones
{"user_id": "u123", "titulo": null, "modo": "cascade"}
```

```json
201
{"id": "…", "user_id": "u123", "titulo": "Nueva conversacion", "modo": "cascade",
 "creada": "2026-12-04T18:00:00", "actualizada": "2026-12-04T18:00:00"}
```

- `user_id` lo entrega el backend; la IA no autentica usuarios, solo comprueba que la sesión sea de ese `user_id` (si no, `404`).
- `modo`: `cascade` (por defecto y recomendado), `local`, `global`, `document`, `agent`.
- Si se crea sin título, queda `"Nueva conversacion"` (sin tilde) y se reemplaza por los primeros 60 caracteres de la primera pregunta.

`GET /sesiones/{id}?user_id=` agrega `mensajes: [{rol, contenido, creado, meta}]`, donde `meta` guarda, en las respuestas, el modo, las fuentes y el tiempo.

## POST /preguntar

```json
{"user_id": "u123", "session_id": "…", "pregunta": "¿Qué es el VTR?", "modo": null, "documento": null}
```

- `modo`: opcional; si es `null` se usa el de la sesión.
- `documento`: obligatorio solo con `modo: "document"` (nombre de archivo); si falta, `400`.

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

### Cómo mostrar las fuentes

| Campo | Regla |
|---|---|
| `fuentes` | Ordenadas por evidencia; la primera es la principal. Máximo 5 (`GIRU_MAX_FUENTES`). Lista vacía en saludos o preguntas conversacionales |
| `documento` | Llave hacia la base de datos (enlace al PDF, estado de vigencia) |
| `fragmento` con valor | Texto **literal** del documento, verificado contra el original. Se puede mostrar entrecomillado como cita |
| `fragmento` = `null` | Documento candidato **sin** cita comprobada. **No** maquetarlo como cita textual |
| `seccion` | Artículo o sección del respaldo, si se pudo ubicar |
| `referencia` | Siempre `null`. Se retira en la próxima versión del contrato |
| `respaldo` | Fracción 0-1 de afirmaciones con respaldo encontrado. Solo con `GIRU_ATRIBUCION=1`; hoy llega `null` |

Garantía: un `fragmento` mostrado existe literalmente en el documento nombrado. No se garantiza que el razonamiento del modelo haya salido solo de ese pasaje. Una respuesta sin ninguna cita verificada es una señal de confianza baja.

**Estado de vigencia:** lo pinta el frontend a partir de la base de datos (llave `documento`), no de la IA.

## POST /preguntar/stream

Mismo cuerpo que `/preguntar`. Responde `text/event-stream` con estos eventos:

| Evento | Datos | Cuándo |
|---|---|---|
| `fase` | `{"fase": "recuperando" \| "herramienta" \| "redactando" \| "verificando", "detalle": "…"}` | Progreso, antes y entre los tokens |
| `token` | `{"t": "…"}` | Fragmento de la respuesta según se escribe |
| `fin` | Igual que la respuesta de `/preguntar` | Una vez, al terminar; trae `fuentes` y la respuesta completa limpia |
| `error` | `{"mensaje": "…"}` | Algo falló; cerrar la conexión |

- Mostrar la respuesta definitiva desde `fin.respuesta`, no la suma de los tokens (en modo `agent` los tokens pueden incluir texto intermedio).
- En modo `global` no hay tokens intermedios: llega un único `token` con todo al final.
- Si hay un proxy delante, desactivar su buffer (ver [DESPLIEGUE.md](DESPLIEGUE.md#red-y-proxy-inverso)).

## POST /buscar

```json
{"consulta": "reglamento de votaciones", "k": 50}
```

```json
{"consulta": "reglamento de votaciones",
 "resultados": [{"documento": "334.2020 DECRETO - Modif Regl Gral. Votaciones y Elecciones.md", "puntaje": 0.8123}]}
```

- `k`: 1 a 100 (por defecto 50). Devuelve documentos únicos, ordenados.
- `puntaje` solo sirve para ordenar; no es una probabilidad.
- Los filtros (tipo, estado, año) los aplica el backend sobre la lista.
- Si la IA no está disponible, el backend usa su búsqueda híbrida propia como respaldo.

## Errores

| Código | Cuándo |
|---|---|
| `400` | `modo: "document"` sin `documento` |
| `401` | Falta `X-API-Key` o no coincide |
| `404` | Sesión inexistente o de otro `user_id` |
| `422` | Cuerpo con formato inválido (validación de FastAPI) |
| `502` | Falló la consulta al grafo o al LLM (el detalle viene en `detail`) |

## Tiempos y concurrencia

- Respuesta típica del chatbot: de 10 a 30 s. `/buscar`: menos de 1 s.
- La API atiende varias preguntas a la vez (3 en paralelo por defecto; las demás esperan en cola, no fallan). Usar un timeout de al menos 120 s.
- La primera consulta tras un reinicio puede tardar más si el precalentamiento no ha terminado.
