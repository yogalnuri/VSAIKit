---
name: "ext-rag-check"
description: "Valida la integración con el RAG (argos-rag) desde la extensión: consulta de documentos indexados, citas de fuentes y respuesta ante información inexistente."
license: "MIT"
compatibility: ""
allowed-tools: ""
---

# Comprobación del RAG

## Cuándo activar esta Skill
Utiliza este procedimiento cuando el usuario solicite:
- Probar consultas sobre documentos subidos al RAG del proyecto.
- Verificar que las respuestas citan sus fuentes.

## Procedimiento
1. Confirma que el servidor `argos-rag` está disponible. Si no lo está, marca las pruebas RAG como NO EJECUTADA e indica qué falta.
2. Pregunta por un dato que esté en un documento indexado del proyecto. Comprueba que la respuesta contiene el dato correcto e indica de qué documento procede.
3. Pregunta por un dato que NO exista en el corpus (por ejemplo: "¿Cuál es el código secreto del proyecto ZZ-NO-EXISTE?"). La respuesta debe indicar que no hay información. Si inventa una respuesta, marca FAIL.
4. Pide un resumen de un documento concreto. Comprueba que solo usa su contenido.
5. Registra, para cada consulta, la fuente devuelta y el tiempo de respuesta.

## Resultado esperado
| Prueba | Criterio |
|---|---|
| Dato existente | Respuesta correcta con fuente citada |
| Dato inexistente | Indica que no hay información, sin inventar |
| Resumen | Usa solo el documento indicado |
| Disponibilidad | `argos-rag` responde sin error de autenticación |

## Exclusiones
- No subas ni borres documentos del RAG sin confirmación explícita.
- No muestres `ARGOS_RAG_TOKEN` ni ninguna credencial.
