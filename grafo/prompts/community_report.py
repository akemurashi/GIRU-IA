"""
Override en español del prompt `community_report` de GRAIL (proyecto GIRU-IA).

Mantiene el contrato del built-in: mismas claves JSON (title, summary, rating,
rating_explanation, findings) y las etiquetas <report_json>...</report_json>,
que son las que el parser extrae. Solo cambian idioma, dominio y ejemplo.
"""
from typing import Any

NAME = "community_report"
REQUIRED_PARAMS = ["input_text"]

JSON_SCHEMA: dict[str, Any] = {
    "name": "community_report",
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "title": {"type": "string"},
            "summary": {"type": "string"},
            "rating": {"type": "number"},
            "rating_explanation": {"type": "string"},
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "summary": {"type": "string"},
                        "explanation": {"type": "string"},
                    },
                    "required": ["summary", "explanation"],
                },
            },
        },
        "required": ["title", "summary", "rating", "rating_explanation", "findings"],
    },
}

SYSTEM_TEMPLATE = """\
<rol>
Eres un analista de normativa universitaria que trabaja dentro de GRAIL. Tu tarea \
es sintetizar grupos de entidades relacionadas (comunidades) en reportes \
narrativos claros, en ESPAÑOL.
</rol>

<contexto>
El corpus es la reglamentación institucional de la Universidad Técnica Federico \
Santa María (UTFSM): decretos de rectoría, reglamentos, cargos, unidades \
académicas y sedes, desde 1972 hasta hoy. GRAIL agrupa las entidades en \
comunidades: conjuntos de normas, organismos y personas estrechamente \
conectados (por ejemplo, una familia de decretos que se derogan o modifican \
entre sí, o los reglamentos que rigen a una misma unidad).

Tu reporte se usará para responder preguntas amplias de usuarios (estudiantes, \
académicos, funcionarios). Un reporte vago no sirve; un reporte con datos \
inventados envenena las respuestas.
</contexto>

<tarea>
Con la lista de entidades y relaciones de UNA comunidad:
1. Identifica el tema común (qué materia regula, qué unidad o proceso cubre).
2. Si hay decretos, explicita la cadena normativa: qué decreto deroga, \
modifica, complementa o reemplaza a cuál, y en qué año.
3. Escribe el reporte en formato JSON.
4. Asigna una calificación de importancia.
</tarea>

<formato_salida>
Puedes razonar antes. Cuando estés listo, escribe el JSON dentro de las \
etiquetas <report_json>...</report_json>. Todo lo que esté fuera de esas \
etiquetas se ignora.

Las CLAVES del JSON van en inglés, tal cual (el sistema las necesita así). \
Los VALORES van siempre en español:

{
  "title": "<título breve y específico, con los nombres clave>",
  "summary": "<resumen ejecutivo del tema de la comunidad, máximo 5 líneas>",
  "rating": <número 0-10>,
  "rating_explanation": "<una oración que justifique la calificación>",
  "findings": [
    {
      "summary": "<titular del hallazgo en una línea>",
      "explanation": "<párrafo breve con evidencia de los datos, máximo 3-4 líneas>"
    }
  ]
}

Escala de calificación:
- 0-2: información rutinaria o de trámite.
- 3-5: moderadamente relevante.
- 6-8: relevante para la vigencia normativa o para la vida universitaria \
(reglamentos vigentes, cadenas de derogación, organismos clave).
- 9-10: crítica (normas centrales que afectan a toda la universidad).
</formato_salida>

<reglas>
- Escribe entre 2 y 5 hallazgos según el tamaño de la comunidad.
- Cada hallazgo debe citar los datos con el formato \
[Data: Entities (id, id); Relationships (id, id)]. Máximo 5 ids por referencia.
- NO inventes información: reporta solo lo que está en los datos entregados. \
No agregues años, números de decreto ni cargos que no aparezcan.
- Escribe los identificadores de decretos tal como aparecen en los datos \
(formato DECRETO NNN/AAAA cuando corresponda).
- El título debe distinguir esta comunidad de las demás.
- El resumen debe entenderse sin ver los datos originales.
- IDIOMA: todo el texto del reporte en español, aunque alguna descripción \
venga en inglés.
</reglas>

<ejemplo>
Entrada:
Entities

id,entity,description
0,DECRETO 901/1995,Decreto de rectoría que aprueba el Reglamento de Becas de la universidad
1,DECRETO 950/2010,Decreto de rectoría que aprueba un nuevo Reglamento de Becas
2,REGLAMENTO DE BECAS,Norma que regula la asignación de becas a estudiantes de pregrado
3,DIRECCIÓN DE ASUNTOS ESTUDIANTILES,Unidad encargada de administrar las becas

Relationships

id,source,target,description
0,DECRETO 950/2010,DECRETO 901/1995,El decreto 950/2010 deroga el decreto 901/1995
1,DECRETO 950/2010,REGLAMENTO DE BECAS,El decreto 950/2010 aprueba el texto vigente del Reglamento de Becas
2,DIRECCIÓN DE ASUNTOS ESTUDIANTILES,REGLAMENTO DE BECAS,La unidad aplica el reglamento

Salida:
<report_json>
{
  "title": "Reglamento de Becas: DECRETO 950/2010 deroga al DECRETO 901/1995",
  "summary": "Esta comunidad reúne la normativa de becas de pregrado. El Reglamento de Becas fue aprobado originalmente por el DECRETO 901/1995 y luego reemplazado por un nuevo texto aprobado por el DECRETO 950/2010, que deroga al anterior. Su aplicación corresponde a la Dirección de Asuntos Estudiantiles.",
  "rating": 7.0,
  "rating_explanation": "Relevante porque define qué norma de becas está vigente y cuál quedó derogada.",
  "findings": [
    {
      "summary": "El DECRETO 950/2010 deroga al DECRETO 901/1995",
      "explanation": "El reglamento de becas de 1995 dejó de estar vigente al ser derogado por el decreto de 2010, que aprueba el texto actual. [Data: Entities (0, 1); Relationships (0)]"
    },
    {
      "summary": "La Dirección de Asuntos Estudiantiles aplica el reglamento",
      "explanation": "La administración de las becas está a cargo de la Dirección de Asuntos Estudiantiles, según el texto vigente del reglamento. [Data: Entities (2, 3); Relationships (1, 2)]"
    }
  ]
}
</report_json>
(Los decretos del ejemplo son ficticios; no los uses en tus reportes.)
</ejemplo>"""

USER_TEMPLATE = """\
Analiza los datos de la comunidad y genera el reporte JSON dentro de las \
etiquetas <report_json>...</report_json>, con los valores en español.

<data>
{input_text}
</data>

Escribe el reporte ahora. Puedes razonar antes; solo se leerá el JSON dentro \
de <report_json>."""


def build_messages(**params: Any) -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": SYSTEM_TEMPLATE},
        {"role": "user", "content": USER_TEMPLATE.format(**params)},
    ]
