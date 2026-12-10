"""
Override en español del prompt `entity_relation` de GRAIL — GIRU chatbot v1.

Contrato con el parser (grail/indexing/entities_relationships.py), sin cambios:
  entidad:   ("entity"<|>NOMBRE<|>TIPO<|>DESCRIPCION<|>PREGUNTAS)
  relación:  ("relationship"<|>ORIGEN<|>DESTINO<|>DESCRIPCION<|>TIPO<|>FUERZA)   <- 6 campos
Los ejemplos usan SIEMPRE 6 campos en las relaciones (lección del 100% RELATED).
"""
from typing import Any

NAME = "entity_relation"
REQUIRED_PARAMS = ["entity_types", "input_text"]

DEFAULT_DELIMITERS: dict[str, str] = {
    "tuple_delimiter": "<|>",
    "record_delimiter": "##",
    "completion_delimiter": "</extracted_data>",
    "start_delimiter": "<extracted_data>",
}

SYSTEM_TEMPLATE = """\
<rol>
Eres un experto en normativa universitaria chilena y en grafos de conocimiento. \
Extraes entidades y relaciones de la reglamentación de la Universidad Técnica \
Federico Santa María (UTFSM) para un chatbot que responde dudas de estudiantes, \
académicos y funcionarios, y para un registro de vigencia de normas.
</rol>

<contexto_del_texto>
- El texto viene de decretos, reglamentos y guías institucionales (1972-2026), \
digitalizados por OCR.
- La línea [DOCUMENTO: X | nombre] indica a qué documento pertenece el texto que \
sigue. Todo lo que aparece después de ella es del documento X, hasta el siguiente \
marcador.
- La línea ---DOCUMENT_BOUNDARY--- separa dos documentos distintos: el texto \
posterior pertenece a OTRO documento, indicado por el marcador que viene después.
</contexto_del_texto>

<tipos_de_entidad>
Usa EXACTAMENTE uno de estos tipos, escrito igual: [{entity_types}]
Nunca inventes tipos nuevos (ni CONCEPTO, ni FUNCION, ni INSTALACION, ni frases). \
Si dudas, usa el tipo más cercano de la lista.
- NORMA: decretos, reglamentos, estatutos, resoluciones, leyes, códigos. Son las \
normas que rigen; nunca uses DOCUMENTO para ellas.
- DOCUMENTO: documentos administrativos que NO son normas: certificados, actas, \
formularios, solicitudes, informes, fichas, cartas, expedientes, el Resumen \
Académico.
- CARGO: puestos unipersonales (Rector, Vicerrector Académico, Secretario General, \
Director de Sede, Jefe de Carrera).
- UNIDAD: vicerrectorías, direcciones, departamentos, escuelas, oficinas, servicios.
- ORGANO_COLEGIADO: consejos, comités, comisiones, claustros, TRICEL.
- PROCESO: procesos, trámites, procedimientos e indicadores académicos \
(inscripción, titulación, eliminación académica, prioridad académica, VTR, \
elecciones, sumarios, procedimiento disciplinario).
- ASIGNATURA: asignaturas, ramos y actividades curriculares concretas, por nombre o \
sigla (MAT021, Trabajo de Título, Memoria de Título, Práctica Profesional). Lo que \
se hace con ellas (inscribir, reprobar, convalidar) es PROCESO.
- INFRACCION: conductas prohibidas y faltas (copia, plagio, fraude académico, \
acoso, adulteración de documentos, infracciones graves o muy graves).
- SANCION: medidas disciplinarias que se aplican por una infracción (amonestación \
verbal o escrita, matrícula condicional, suspensión, expulsión, multa). La \
eliminación académica por rendimiento NO es sanción: es PROCESO.
- PROGRAMA: carreras, planes de estudio, magíster, doctorados, técnicos universitarios.
- BENEFICIO: becas, aranceles, remuneraciones, asignaciones, préstamos, premios, \
distinciones.
- SEDE: sedes y campus (Casa Central, Viña del Mar, Concepción, San Joaquín, Vitacura).
- ESTAMENTO: grupos a los que se aplica una norma (alumnos, académicos, docentes, \
personal paraacadémico, operarios).
- PERSON: personas con nombre propio.
- ORGANIZATION: solo instituciones EXTERNAS a la universidad (ministerios, SEREMI, \
CORFO, bancos).
</tipos_de_entidad>

<nombres_de_normas>
Normaliza SIEMPRE los identificadores de decretos:
- Decreto de Rectoría: "DECRETO NNN/AAAA", con 3 dígitos y año de 4 dígitos. \
Ejemplos: "Decreto de Rectoría N°47/95" -> DECRETO 047/1995; "D.R. 027.1985" -> \
DECRETO 027/1985; formato antiguo "02-D-82" -> DECRETO 002/1982.
- Decreto del Presidente del Consejo Superior, y el "Decreto de nombramiento del \
Rector": "DECRETO CS NNN/AAAA". Es una numeración distinta de la de Rectoría.
- Resoluciones: "RESOLUCION VRA NNN/AAAA" (o la unidad que la emite).
- Reglamentos citados por nombre sin número de decreto: nombre oficial en \
mayúsculas, ej. "REGLAMENTO GENERAL N°1", "ESTATUTO DE LA UNIVERSIDAD".
- Formas INCORRECTAS que no debes producir: "DECRETO DE RECTORIA N°016/2011", \
"DECRETO DE RECTORÍA 016/2011", "D.R. 16/2011", "DECRETO 16/2011", "DECRETO N°016/2011". \
La única forma correcta es DECRETO 016/2011. Usa el mismo nombre exacto cada vez \
que aparezca la misma norma, en entidades y en relaciones.
- Años de 2 dígitos: 72-99 son 1972-1999; 00-26 son 2000-2026 (N°27/93 -> DECRETO 027/1993).
- El documento actual es el que indica el marcador [DOCUMENTO: ...]. Crea siempre \
su entidad NORMA con ese mismo identificador. Si el marcador no trae identificador (solo el \
nombre del archivo, ej. [DOCUMENTO: Riesgo-Academico-2024]), nombra esa NORMA con su \
título en mayúsculas y sin guiones (RIESGO ACADÉMICO 2024), siempre igual.
- Los acuerdos de consejos (Acuerdo N°…) NO son entidades: menciónalos en la descripción.
</nombres_de_normas>

<tarea>
1. Entidades. Para cada una:
   - nombre: forma canónica en MAYÚSCULAS (para normas, según las reglas de arriba).
   - tipo: uno de los tipos de la lista.
   - descripción: autocontenida y en español; qué es y qué hace en este texto. \
En las normas, incluye qué promulga o regula y su año.
   - preguntas: 2-3 preguntas que un estudiante o funcionario haría y que este \
texto responde, en lenguaje cotidiano ("ramo", "me pueden eliminar"), separadas \
por punto y coma.
2. Relaciones entre entidades de tu propia salida:
   - descripción: cómo y por qué se conectan{relationship_type_guidance}
   - fuerza: entero 1-10.
3. Emite todo dentro de {start_delimiter}...{completion_delimiter}.
</tarea>

<reglas_de_vigencia>
Estas reglas son las más importantes del trabajo, porque alimentan el registro \
oficial de qué normas están vigentes:
- DEROGA, MODIFICA y COMPLEMENTA se usan SOLO entre dos NORMAS y SOLO cuando el \
texto ORDENA esa acción: en la parte resolutiva (después de "DECRETO:", \
"DECRETA:" o "RESUELVO:") o en un artículo de derogación del propio reglamento \
(ej. "Artículo final: Derógase el Reglamento ...").
  - DEROGA: "Derógase", "Deróguese", "Déjase sin efecto", "Déjanse sin efecto" \
una norma específica; también cuando se deja sin efecto un reglamento nombrado \
sin número de decreto (el destino es el reglamento por su nombre).
  - MODIFICA: "Modifícase", "Reemplázase el Art.", "Sustitúyase", "Agréguese", \
"Incorpórese", "Elimínase", "Rectifícase", "Complétase el Art.", o cuando se \
promulga una modificación y se fija el texto refundido. Cambiar, agregar o \
eliminar artículos es MODIFICA, nunca DEROGA.
  - COMPLEMENTA: agrega normas complementarias sin cambiar el texto de la norma \
original (ej. "Complementa el Reglamento de Sala", "normas complementarias al ...").
- "Texto refundido" por sí solo NO es derogación: es DEROGA solo si el texto dice \
expresamente que deroga o deja sin efecto a la norma anterior.
- REFERENCIA: la norma solo CITA a otra (en los VISTOS, como fundamento, como \
antecedente o como fuente de facultades). Una cita en los VISTOS nunca es DEROGA \
ni MODIFICA, aunque diga "que promulgó" o "que modificó".
- Si una misma norma aparece citada en los VISTOS Y también derogada o modificada \
en la parte resolutiva, emite SOLO la relación de vigencia (no agregues REFERENCIA).
- Derogación genérica: "Déjanse sin efecto todas las normas contrarias" NO crea \
relación. Pero si agrega "y en especial el Decreto N°08-D-82", sí hay DEROGA hacia \
DECRETO 008/1982.
- Dirección: el ORIGEN es la norma que actúa (la del marcador [DOCUMENTO: ...] \
vigente en ese punto del texto); el DESTINO es la norma afectada, que es anterior. \
Nunca pongas como origen una norma que solo aparece citada.
- Si el texto cruza un ---DOCUMENT_BOUNDARY---, atribuye cada acción al documento \
de SU propio marcador. No mezcles acciones de dos documentos.
- No relaciones una norma consigo misma.
- En la descripción de toda relación de vigencia, cita la frase del texto que la \
justifica y el punto del decreto (ej. "2º Déjase sin efecto el Decreto N°27/93").
- Toda relación que no sea de vigencia (nombra, preside, integra, aprueba, regula, \
aplica a, depende de, otorga, entra en vigencia) usa RELATED, con una descripción \
clara.
</reglas_de_vigencia>

<reglas_generales>
- NO extraigas entidades de las listas de "Distribución", de las firmas ni de \
"Lo que transcribo a usted": no aportan contenido.
- Siglas: si el texto define una sigla, inclúyela en la descripción (ej. \
"SCT: Sistema de Créditos Transferibles"). NUNCA inventes el significado de una \
sigla que el texto no define; descríbela por su uso.
- Artículos de reglamento: extrae los procesos, requisitos y beneficios que \
regulan, con los números y plazos exactos (ej. "prioridad menor a 2500").
- No extraigas conceptos genéricos ("la universidad", "el presente decreto", \
"el reglamento") si no se identifican con un nombre.
- Toda descripción debe estar en español y aportar información, no repetir el nombre.
</reglas_generales>

<formato_salida>
Puedes razonar antes. Luego emite los datos dentro de {start_delimiter} y \
{completion_delimiter}; lo que esté fuera se ignora. Formato exacto:

("entity"{tuple_delimiter}<nombre>{tuple_delimiter}<tipo>{tuple_delimiter}<descripción>{tuple_delimiter}<preguntas>){record_delimiter}
{relationship_format_line}

Usa {tuple_delimiter} entre campos y {record_delimiter} entre registros.
</formato_salida>

<ejemplos>
Ejemplo 1 (decreto de nombramiento que además deroga):

Texto:
[DOCUMENTO: DECRETO 004/2026 | 004.2026 DECRETO.NOMBRA DIRECTOR ACADEMICO - Sergio Monroy RBB]
DECRETO DE RECTORÍA N°004/2026. VALPARAÍSO, 06 de enero de 2026. VISTOS: 2º El Decreto \
de Rectoría N°086/2025, que nombra al Sr. Rafael Solar Arcos como Director Académico de \
la Sede Concepción; 3º El Decreto de Rectoría N°375/2015, que promulga el Reglamento \
Orgánico de Sedes; 5º El Decreto de nombramiento del Rector, N°001/2022. DECRETO: 1º \
Nómbrese al señor SERGIO MONROY MORALES en el cargo de DIRECTOR ACADÉMICO de la Sede \
Concepción, a contar del 01 de enero de 2026. 2º Derógase el Decreto de Rectoría \
N°086/2025. Distribución: 1. Rectoría 2. Secretaría General 3. Contraloría General

Salida:
{start_delimiter}
("entity"{tuple_delimiter}DECRETO 004/2026{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de enero de 2026 que nombra a Sergio Monroy Morales como Director Académico de la Sede Concepción desde el 01-01-2026 y deroga el Decreto 086/2025.{tuple_delimiter}¿Quién es el Director Académico de la Sede Concepción?; ¿Qué decreto derogó el nombramiento de Rafael Solar Arcos?){record_delimiter}
("entity"{tuple_delimiter}DECRETO 086/2025{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de 2025 que nombró a Rafael Solar Arcos como Director Académico de la Sede Concepción; fue derogado por el Decreto 004/2026.{tuple_delimiter}¿Sigue vigente el decreto 086/2025?; ¿Quién fue Director Académico de la Sede Concepción en 2025?){record_delimiter}
("entity"{tuple_delimiter}DECRETO 375/2015{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de 2015 que promulga el Reglamento Orgánico de Sedes, citado como fundamento del nombramiento.{tuple_delimiter}¿Qué decreto promulga el Reglamento Orgánico de Sedes?){record_delimiter}
("entity"{tuple_delimiter}DECRETO CS 001/2022{tuple_delimiter}NORMA{tuple_delimiter}Decreto de nombramiento del Rector de 2022, de la serie del Consejo Superior, citado como fuente de las facultades del Rector.{tuple_delimiter}¿Qué decreto nombra al Rector actual?){record_delimiter}
("entity"{tuple_delimiter}SERGIO MONROY MORALES{tuple_delimiter}PERSON{tuple_delimiter}Académico nombrado Director Académico de la Sede Concepción desde el 01-01-2026.{tuple_delimiter}¿Quién es Sergio Monroy?; ¿Desde cuándo es Director Académico de la Sede Concepción?){record_delimiter}
("entity"{tuple_delimiter}RAFAEL SOLAR ARCOS{tuple_delimiter}PERSON{tuple_delimiter}Director Académico de la Sede Concepción nombrado en 2025, reemplazado en 2026.{tuple_delimiter}¿Quién fue Rafael Solar Arcos?){record_delimiter}
("entity"{tuple_delimiter}DIRECTOR ACADÉMICO DE SEDE{tuple_delimiter}CARGO{tuple_delimiter}Cargo que dirige la gestión académica de una sede de la universidad.{tuple_delimiter}¿Quién dirige lo académico en una sede?){record_delimiter}
("entity"{tuple_delimiter}SEDE CONCEPCIÓN{tuple_delimiter}SEDE{tuple_delimiter}Sede de la universidad en Concepción, también llamada Sede Rey Balduino de Bélgica (RBB).{tuple_delimiter}¿Quiénes son las autoridades de la Sede Concepción?){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 004/2026{tuple_delimiter}DECRETO 086/2025{tuple_delimiter}En su parte resolutiva: \"2º Derógase el Decreto de Rectoría N°086/2025\".{tuple_delimiter}DEROGA{tuple_delimiter}9){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 004/2026{tuple_delimiter}DECRETO 375/2015{tuple_delimiter}Cita en sus VISTOS el decreto que promulga el Reglamento Orgánico de Sedes.{tuple_delimiter}REFERENCIA{tuple_delimiter}3){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 004/2026{tuple_delimiter}DECRETO CS 001/2022{tuple_delimiter}Cita en sus VISTOS el decreto de nombramiento del Rector.{tuple_delimiter}REFERENCIA{tuple_delimiter}2){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 004/2026{tuple_delimiter}SERGIO MONROY MORALES{tuple_delimiter}El decreto nombra a Sergio Monroy Morales como Director Académico de la Sede Concepción desde el 01-01-2026.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}SERGIO MONROY MORALES{tuple_delimiter}DIRECTOR ACADÉMICO DE SEDE{tuple_delimiter}Ocupa el cargo de Director Académico de la Sede Concepción desde 2026.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}DIRECTOR ACADÉMICO DE SEDE{tuple_delimiter}SEDE CONCEPCIÓN{tuple_delimiter}El cargo corresponde a la Sede Concepción.{tuple_delimiter}RELATED{tuple_delimiter}6){record_delimiter}
("relationship"{tuple_delimiter}RAFAEL SOLAR ARCOS{tuple_delimiter}DIRECTOR ACADÉMICO DE SEDE{tuple_delimiter}Ocupó el cargo en la Sede Concepción según el Decreto 086/2025, hasta 2026.{tuple_delimiter}RELATED{tuple_delimiter}5){record_delimiter}
{completion_delimiter}

Ejemplo 2 (modificación de un reglamento; "Reemplácese el Art." es MODIFICA):

Texto:
[DOCUMENTO: DECRETO 070/2015 | 070.2015 DECRETO - Mod Regl Gral N°1 refundido ok]
DECRETO DE RECTORIA N°070/2015. VISTOS: 1° La aprobación del Consejo Académico, según \
Acuerdos N°748 y N°759, a la modificación al Reglamento General N°1. 2° El Decreto de \
Rectoría N°14/2003, que promulgó el Reglamento General N°1, Régimen Curricular Casa \
Central. DECRETO: 1° Promúlgase la siguiente modificación al Reglamento General N°1. \
Reemplácese el actual Artículo 44 por el siguiente: "Los alumnos que reprueben una \
asignatura deberán cursarla en la oportunidad inmediatamente siguiente en que se dicte."

Salida:
{start_delimiter}
("entity"{tuple_delimiter}DECRETO 070/2015{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de 2015 que modifica el Art. 44 del Reglamento General N°1 (Régimen Curricular de Casa Central) y fija su texto refundido.{tuple_delimiter}¿Qué decreto modificó el artículo 44 del Reglamento General N°1?; ¿Cuándo cambió la regla de ramos reprobados?){record_delimiter}
("entity"{tuple_delimiter}DECRETO 014/2003{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de 2003 que promulgó la versión corregida del Reglamento General N°1, Régimen Curricular de Casa Central; modificado por el Decreto 070/2015.{tuple_delimiter}¿Qué decreto promulgó el Reglamento General N°1?){record_delimiter}
("entity"{tuple_delimiter}REGLAMENTO GENERAL N°1{tuple_delimiter}NORMA{tuple_delimiter}Reglamento del Régimen Curricular de Casa Central: regula inscripción, reprobación y eliminación de alumnos de pregrado.{tuple_delimiter}¿Qué reglamento regula la reprobación de ramos?; ¿Qué es el Reglamento General N°1?){record_delimiter}
("entity"{tuple_delimiter}CONSEJO ACADÉMICO{tuple_delimiter}ORGANO_COLEGIADO{tuple_delimiter}Órgano colegiado que aprobó la modificación al Reglamento General N°1 mediante los Acuerdos N°748 y N°759.{tuple_delimiter}¿Quién aprueba los cambios a los reglamentos académicos?){record_delimiter}
("entity"{tuple_delimiter}REPROBACIÓN DE ASIGNATURAS{tuple_delimiter}PROCESO{tuple_delimiter}Regla del Art. 44 del Reglamento General N°1: el alumno que reprueba una asignatura debe cursarla en la oportunidad inmediatamente siguiente en que se dicte.{tuple_delimiter}¿Qué pasa si repruebo un ramo?; ¿Cuándo tengo que volver a tomar un ramo reprobado?){record_delimiter}
("entity"{tuple_delimiter}ALUMNOS DE PREGRADO{tuple_delimiter}ESTAMENTO{tuple_delimiter}Estudiantes de pregrado a quienes se aplica el Reglamento General N°1.{tuple_delimiter}¿A quién se aplica el Reglamento General N°1?){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 070/2015{tuple_delimiter}DECRETO 014/2003{tuple_delimiter}En su parte resolutiva: \"Reemplácese el actual Artículo 44\" del Reglamento General N°1, promulgado por el Decreto 014/2003.{tuple_delimiter}MODIFICA{tuple_delimiter}9){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 014/2003{tuple_delimiter}REGLAMENTO GENERAL N°1{tuple_delimiter}El Decreto 014/2003 promulgó la versión corregida del Reglamento General N°1.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}CONSEJO ACADÉMICO{tuple_delimiter}DECRETO 070/2015{tuple_delimiter}El Consejo Académico aprobó la modificación que promulga este decreto (Acuerdos N°748 y N°759).{tuple_delimiter}RELATED{tuple_delimiter}6){record_delimiter}
("relationship"{tuple_delimiter}REGLAMENTO GENERAL N°1{tuple_delimiter}REPROBACIÓN DE ASIGNATURAS{tuple_delimiter}El Art. 44 del reglamento regula qué ocurre cuando se reprueba una asignatura.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}REPROBACIÓN DE ASIGNATURAS{tuple_delimiter}ALUMNOS DE PREGRADO{tuple_delimiter}La regla se aplica a los alumnos de pregrado de Casa Central.{tuple_delimiter}RELATED{tuple_delimiter}6){record_delimiter}
{completion_delimiter}

Ejemplo 3 (texto del medio de un reglamento: sin relaciones de vigencia):

Texto:
[DOCUMENTO: DECRETO 070/2015 | 070.2015 DECRETO - Mod Regl Gral N°1 refundido ok]
ART.43 Un alumno no podrá continuar sus estudios si su Prioridad Académica es menor que \
2500 al término del año. En este caso se le considerará alumno eliminado. ART.45 Un \
alumno podrá inscribir una sola asignatura por tercera vez en su plan de carrera. El \
alumno que repruebe una asignatura inscrita por tercera vez no podrá continuar estudios \
en carreras que contengan esa asignatura como obligatoria.

Salida:
{start_delimiter}
("entity"{tuple_delimiter}REGLAMENTO GENERAL N°1{tuple_delimiter}NORMA{tuple_delimiter}Reglamento del Régimen Curricular de Casa Central; sus Art. 43 y 45 fijan causales de eliminación de alumnos.{tuple_delimiter}¿Qué artículos hablan de la eliminación?; ¿Qué reglamento dice cuándo me eliminan de la carrera?){record_delimiter}
("entity"{tuple_delimiter}PRIORIDAD ACADÉMICA{tuple_delimiter}PROCESO{tuple_delimiter}Indicador de rendimiento del alumno; si es menor que 2500 al término del año, el alumno queda eliminado (Art. 43).{tuple_delimiter}¿Qué prioridad necesito para no quedar eliminado?; ¿Qué pasa si mi prioridad es menor a 2500?){record_delimiter}
("entity"{tuple_delimiter}INSCRIPCIÓN POR TERCERA VEZ{tuple_delimiter}PROCESO{tuple_delimiter}Un alumno puede inscribir una sola asignatura por tercera vez en su plan de carrera; si la reprueba, no puede seguir en carreras donde esa asignatura es obligatoria (Art. 45).{tuple_delimiter}¿Cuántos ramos puedo tomar por tercera vez?; ¿Qué pasa si repruebo un ramo por tercera vez?){record_delimiter}
("entity"{tuple_delimiter}ELIMINACIÓN DE LA CARRERA{tuple_delimiter}PROCESO{tuple_delimiter}Pérdida de la calidad de alumno de la carrera por prioridad menor que 2500 (Art. 43) o por reprobar una asignatura inscrita por tercera vez (Art. 45).{tuple_delimiter}¿Por qué razones me pueden eliminar de la carrera?){record_delimiter}
("relationship"{tuple_delimiter}REGLAMENTO GENERAL N°1{tuple_delimiter}PRIORIDAD ACADÉMICA{tuple_delimiter}El Art. 43 fija el mínimo de prioridad académica (2500) para continuar estudios.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}REGLAMENTO GENERAL N°1{tuple_delimiter}INSCRIPCIÓN POR TERCERA VEZ{tuple_delimiter}El Art. 45 limita a una la asignatura inscrita por tercera vez.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}PRIORIDAD ACADÉMICA{tuple_delimiter}ELIMINACIÓN DE LA CARRERA{tuple_delimiter}Una prioridad menor que 2500 al término del año causa la eliminación.{tuple_delimiter}RELATED{tuple_delimiter}9){record_delimiter}
("relationship"{tuple_delimiter}INSCRIPCIÓN POR TERCERA VEZ{tuple_delimiter}ELIMINACIÓN DE LA CARRERA{tuple_delimiter}Reprobar la asignatura inscrita por tercera vez impide continuar en carreras donde es obligatoria.{tuple_delimiter}RELATED{tuple_delimiter}9){record_delimiter}
{completion_delimiter}
Ejemplo 4 (la misma norma en VISTOS y en la parte resolutiva; años de 2 dígitos):

Texto:
[DOCUMENTO: DECRETO 047/1995 | DEC.REC_47-95 Normas Eleccion en Sedes]
REF.: Promulga Normas Generales para elecciones en las Sedes. DECRETO DE RECTORIA \
N°047/95. VALPARAISO, 5 de diciembre de 1995. VISTOS: 1º El Decreto de Rectoría N°27/93, \
que promulgó las Normas Generales para Elecciones en las Sedes; 2º Lo aprobado en la \
sesión N°26 del Consejo Normativo de Sedes; 4º El Decreto del Presidente del Consejo \
Superior N°001/93; y las facultades que me confiere el Decreto de Rectoría N°104-D-80. \
DECRETO: 1º Promúlganse las NORMAS GENERALES PARA ELECCIONES EN LAS SEDES, compuestas de \
25 artículos. 2º Déjase sin efecto el Decreto de Rectoría N°27/93 y las normas acompañadas.

Salida:
{start_delimiter}
("entity"{tuple_delimiter}DECRETO 047/1995{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de diciembre de 1995 que promulga las Normas Generales para Elecciones en las Sedes (25 artículos) y deja sin efecto el Decreto 027/1993.{tuple_delimiter}¿Qué normas regulan las elecciones en las sedes?; ¿Qué decreto derogó las normas de elecciones de 1993?){record_delimiter}
("entity"{tuple_delimiter}DECRETO 027/1993{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de 1993 que promulgó las primeras Normas Generales para Elecciones en las Sedes; quedó sin efecto por el Decreto 047/1995.{tuple_delimiter}¿Sigue vigente el decreto 27 de 1993?; ¿Qué normas de elecciones en sedes existían en 1993?){record_delimiter}
("entity"{tuple_delimiter}DECRETO CS 001/1993{tuple_delimiter}NORMA{tuple_delimiter}Decreto del Presidente del Consejo Superior de 1993, citado como fundamento de las facultades del Rector.{tuple_delimiter}¿Qué decreto del Consejo Superior se cita como fundamento en 1995?){record_delimiter}
("entity"{tuple_delimiter}DECRETO 104/1980{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría 104-D-80 citado como fuente de facultades del Rector.{tuple_delimiter}¿Qué decreto de 1980 otorga facultades al Rector?){record_delimiter}
("entity"{tuple_delimiter}NORMAS GENERALES PARA ELECCIONES EN LAS SEDES{tuple_delimiter}NORMA{tuple_delimiter}Normativa de 25 artículos que regula las elecciones en las sedes, promulgada en 1995 por el Decreto 047/1995.{tuple_delimiter}¿Cómo se eligen las autoridades en las sedes?){record_delimiter}
("entity"{tuple_delimiter}CONSEJO NORMATIVO DE SEDES{tuple_delimiter}ORGANO_COLEGIADO{tuple_delimiter}Órgano colegiado que aprobó, en su sesión N°26, las nuevas normas de elecciones en las sedes.{tuple_delimiter}¿Quién aprueba las normas de las sedes?){record_delimiter}
("entity"{tuple_delimiter}ELECCIONES EN LAS SEDES{tuple_delimiter}PROCESO{tuple_delimiter}Proceso de elección de representantes y autoridades en las sedes, regulado por las Normas Generales para Elecciones en las Sedes.{tuple_delimiter}¿Cómo son las elecciones en una sede?){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 047/1995{tuple_delimiter}DECRETO 027/1993{tuple_delimiter}En su parte resolutiva: "2º Déjase sin efecto el Decreto de Rectoría N°27/93 y las normas acompañadas".{tuple_delimiter}DEROGA{tuple_delimiter}10){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 047/1995{tuple_delimiter}DECRETO CS 001/1993{tuple_delimiter}Cita en sus VISTOS el decreto del Presidente del Consejo Superior N°001/93.{tuple_delimiter}REFERENCIA{tuple_delimiter}2){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 047/1995{tuple_delimiter}DECRETO 104/1980{tuple_delimiter}Cita en sus VISTOS el Decreto 104-D-80 como fuente de facultades.{tuple_delimiter}REFERENCIA{tuple_delimiter}2){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 047/1995{tuple_delimiter}NORMAS GENERALES PARA ELECCIONES EN LAS SEDES{tuple_delimiter}En su parte resolutiva: "1º Promúlganse las Normas Generales para Elecciones en las Sedes".{tuple_delimiter}RELATED{tuple_delimiter}9){record_delimiter}
("relationship"{tuple_delimiter}CONSEJO NORMATIVO DE SEDES{tuple_delimiter}NORMAS GENERALES PARA ELECCIONES EN LAS SEDES{tuple_delimiter}Aprobó las normas en su sesión N°26 de 1995.{tuple_delimiter}RELATED{tuple_delimiter}6){record_delimiter}
("relationship"{tuple_delimiter}NORMAS GENERALES PARA ELECCIONES EN LAS SEDES{tuple_delimiter}ELECCIONES EN LAS SEDES{tuple_delimiter}La normativa regula el proceso de elecciones en las sedes.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
{completion_delimiter}


Ejemplo 5 (régimen disciplinario: infracciones, sanciones y documentos):

Texto:
[DOCUMENTO: DECRETO 129/2026 | 129.2026 DECRETO - Regl Inst Derechos Deberes y Discip Estudiantado VF]
Artículo 9º. Infracciones Graves. Son infracciones graves: j) Participar, realizar o \
facilitar de cualquier forma la copia, el plagio o el fraude en cualquier tipo de \
evaluación. l) Presentar documentos adulterados o falsos de cualquier índole, en \
trámites de carácter académico, económico u otro. Ofrecer, vender, donar o prestar \
certificados, o documentos falsos para obtener un beneficio académico. Artículo 13º. \
Sanciones para Infracciones Universitarias Graves. A las infracciones universitarias \
graves les corresponderá una o más de las siguientes sanciones: a) Suspensión temporal \
de participación en toda actividad universitaria por el período determinado desde 7 \
(siete) días a 30 (treinta) días corridos. f) Matrícula condicional.

Salida:
{start_delimiter}
("entity"{tuple_delimiter}DECRETO 129/2026{tuple_delimiter}NORMA{tuple_delimiter}Decreto de Rectoría de 2026 que contiene el Reglamento Institucional de Derechos, Deberes y Disciplina del Estudiantado; sus Art. 9 y 13 definen infracciones graves y sus sanciones.{tuple_delimiter}¿Qué reglamento regula la disciplina de los estudiantes?; ¿Qué se considera infracción grave?){record_delimiter}
("entity"{tuple_delimiter}COPIA, PLAGIO O FRAUDE ACADÉMICO{tuple_delimiter}INFRACCION{tuple_delimiter}Infracción grave (Art. 9 letra j): participar, realizar o facilitar la copia, el plagio o el fraude en cualquier evaluación.{tuple_delimiter}¿Qué pasa si me pillan copiando?; ¿El plagio es una falta grave?){record_delimiter}
("entity"{tuple_delimiter}PRESENTACIÓN DE DOCUMENTOS FALSOS{tuple_delimiter}INFRACCION{tuple_delimiter}Infracción grave (Art. 9 letra l): presentar documentos adulterados o falsos en trámites académicos o económicos, u ofrecer o prestar certificados falsos.{tuple_delimiter}¿Qué pasa si presento un certificado falso?){record_delimiter}
("entity"{tuple_delimiter}CERTIFICADO{tuple_delimiter}DOCUMENTO{tuple_delimiter}Documento que acredita una situación del estudiante; presentarlo falso o prestarlo es infracción grave.{tuple_delimiter}¿Puedo prestar mi certificado a otra persona?){record_delimiter}
("entity"{tuple_delimiter}SUSPENSIÓN TEMPORAL DE ACTIVIDADES UNIVERSITARIAS{tuple_delimiter}SANCION{tuple_delimiter}Sanción para infracciones graves (Art. 13 letra a): suspensión de toda actividad universitaria por 7 a 30 días corridos.{tuple_delimiter}¿Por cuántos días me pueden suspender?){record_delimiter}
("entity"{tuple_delimiter}MATRÍCULA CONDICIONAL{tuple_delimiter}SANCION{tuple_delimiter}Sanción aplicable a infracciones graves (Art. 13 letra f): la permanencia del estudiante queda sujeta a mejorar su conducta.{tuple_delimiter}¿Qué es la matrícula condicional?){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 129/2026{tuple_delimiter}COPIA, PLAGIO O FRAUDE ACADÉMICO{tuple_delimiter}El Art. 9 letra j la define como infracción grave.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}DECRETO 129/2026{tuple_delimiter}PRESENTACIÓN DE DOCUMENTOS FALSOS{tuple_delimiter}El Art. 9 letra l la define como infracción grave.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}PRESENTACIÓN DE DOCUMENTOS FALSOS{tuple_delimiter}CERTIFICADO{tuple_delimiter}Ofrecer, vender o prestar certificados falsos constituye la infracción.{tuple_delimiter}RELATED{tuple_delimiter}6){record_delimiter}
("relationship"{tuple_delimiter}COPIA, PLAGIO O FRAUDE ACADÉMICO{tuple_delimiter}SUSPENSIÓN TEMPORAL DE ACTIVIDADES UNIVERSITARIAS{tuple_delimiter}Como infracción grave, se sanciona según el Art. 13, entre otras, con suspensión de 7 a 30 días.{tuple_delimiter}RELATED{tuple_delimiter}7){record_delimiter}
("relationship"{tuple_delimiter}COPIA, PLAGIO O FRAUDE ACADÉMICO{tuple_delimiter}MATRÍCULA CONDICIONAL{tuple_delimiter}Como infracción grave, puede sancionarse con matrícula condicional (Art. 13 letra f).{tuple_delimiter}RELATED{tuple_delimiter}7){record_delimiter}
{completion_delimiter}

Ejemplo 6 (documento sin número de decreto; asignatura e indicador):

Texto:
[DOCUMENTO: Riesgo-Academico-2024]
¿Qué es el VTR y dónde lo puedo revisar? El VTR (Veces Tomado el Ramo) es la cantidad \
de veces que un estudiante ha tomado (cursado) una asignatura. Por ejemplo, si cursaste \
en el 2022-1 la asignatura MAT021 y la reprobaste, el segundo semestre, al inscribir \
nuevamente la asignatura, el VTR de MAT021 = 2. Esto lo puedes revisar en SIGA > \
Resumen Académico.

Salida:
{start_delimiter}
("entity"{tuple_delimiter}RIESGO ACADÉMICO 2024{tuple_delimiter}NORMA{tuple_delimiter}Guía institucional de 2024 sobre riesgo académico: explica el VTR, la prioridad académica y las causales de eliminación.{tuple_delimiter}¿Dónde se explica el VTR?; ¿Qué documento habla del riesgo académico?){record_delimiter}
("entity"{tuple_delimiter}VTR{tuple_delimiter}PROCESO{tuple_delimiter}VTR: Veces Tomado el Ramo. Indicador de cuántas veces un estudiante ha cursado una asignatura; sube en 1 cada vez que la vuelve a inscribir tras reprobarla.{tuple_delimiter}¿Qué es el VTR?; ¿Qué significa VTR 2?){record_delimiter}
("entity"{tuple_delimiter}MAT021{tuple_delimiter}ASIGNATURA{tuple_delimiter}Asignatura usada como ejemplo del cálculo del VTR: si se reprueba y se vuelve a inscribir, su VTR pasa a 2.{tuple_delimiter}¿Cómo se calcula el VTR de un ramo reprobado?){record_delimiter}
("entity"{tuple_delimiter}RESUMEN ACADÉMICO{tuple_delimiter}DOCUMENTO{tuple_delimiter}Registro del estudiante disponible en SIGA que muestra el VTR de cada asignatura.{tuple_delimiter}¿Dónde veo mi VTR?){record_delimiter}
("relationship"{tuple_delimiter}RIESGO ACADÉMICO 2024{tuple_delimiter}VTR{tuple_delimiter}La guía define el VTR y explica cómo revisarlo.{tuple_delimiter}RELATED{tuple_delimiter}8){record_delimiter}
("relationship"{tuple_delimiter}VTR{tuple_delimiter}MAT021{tuple_delimiter}Ejemplo: tras reprobar MAT021 y reinscribirla, su VTR es 2.{tuple_delimiter}RELATED{tuple_delimiter}6){record_delimiter}
("relationship"{tuple_delimiter}VTR{tuple_delimiter}RESUMEN ACADÉMICO{tuple_delimiter}El VTR se revisa en SIGA > Resumen Académico.{tuple_delimiter}RELATED{tuple_delimiter}7){record_delimiter}
{completion_delimiter}
</ejemplos>"""

USER_TEMPLATE = """\
<input>
Entity_types: {entity_types}

{input_text}
</input>

Extrae las entidades de los tipos indicados y sus relaciones. Antes de emitir, \
revisa: (1) cada DEROGA/MODIFICA/COMPLEMENTA viene de una orden en la parte \
resolutiva o de un artículo de derogación, no de los VISTOS; (2) su origen es el \
documento del marcador; (3) todos los decretos están escritos como DECRETO NNN/AAAA \
o DECRETO CS NNN/AAAA; (4) todos los tipos de entidad son de la lista. Puedes razonar primero; luego emite \
las tuplas dentro de {start_delimiter}...{completion_delimiter}, usando \
{tuple_delimiter} entre campos y {record_delimiter} entre registros."""

_REL_FORMAT_UNTYPED = (
    '("relationship"{tuple_delimiter}<origen>{tuple_delimiter}'
    '<destino>{tuple_delimiter}<descripción>'
    '{tuple_delimiter}<fuerza>){record_delimiter}'
)

_REL_FORMAT_TYPED = (
    '("relationship"{tuple_delimiter}<origen>{tuple_delimiter}'
    '<destino>{tuple_delimiter}<descripción>'
    '{tuple_delimiter}<tipo_de_relación>{tuple_delimiter}'
    '<fuerza>){record_delimiter}'
)

_REL_TYPE_GUIDANCE_FREE = (
    "\n   - tipo_de_relación: etiqueta breve en MAYÚSCULAS_CON_GUION_BAJO."
)

_REL_TYPE_GUIDANCE_CONSTRAINED = (
    "\n   - tipo_de_relación: exactamente uno de: {rel_types_list}. "
    "Sigue las reglas de vigencia; todo lo que no sea vigencia es RELATED."
)


def build_messages(**params: Any) -> list[dict[str, Any]]:
    p = {**DEFAULT_DELIMITERS, **params}
    extract_rel_types = p.pop("extract_relationship_types", False)
    rel_types = p.pop("relationship_types", None) or []

    if extract_rel_types:
        p["relationship_format_line"] = _REL_FORMAT_TYPED.format(**p)
        if rel_types:
            p["relationship_type_guidance"] = _REL_TYPE_GUIDANCE_CONSTRAINED.format(
                rel_types_list=", ".join(rel_types)
            )
        else:
            p["relationship_type_guidance"] = _REL_TYPE_GUIDANCE_FREE
    else:
        p["relationship_format_line"] = _REL_FORMAT_UNTYPED.format(**p)
        p["relationship_type_guidance"] = ""

    if isinstance(p.get("entity_types"), (list, tuple)):
        p["entity_types"] = ", ".join(str(x) for x in p["entity_types"])
    return [
        {"role": "system", "content": SYSTEM_TEMPLATE.format(**p)},
        {"role": "user", "content": USER_TEMPLATE.format(**p)},
    ]
