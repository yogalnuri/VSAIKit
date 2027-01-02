# Guía de campos – Argos Extension Tester

Campos obligatorios (sin valor por defecto en el backend) y tooltips para cada campo.
Fuente: `backend/app/schemas/configuration.py` y `backend/app/schemas/project.py`.

> Los esquemas usan `extra="forbid"`: los tooltips no deben incluirse en los JSON del paquete, solo en la UI.

## Prompt

**Obligatorio:** `slug`. Los demás tienen valor por defecto.

| Campo | Obligatorio | Tooltip |
|---|---|---|
| name | No (vacío por defecto, máx. 100) | Nombre visible del prompt en la lista. |
| slug | **Sí** (1–100) | Identificador corto sin espacios (p. ej. `argos-extension-tester-system`). Se usa para referenciar el prompt. |
| prompt_type | No (`user`) | `system` define instrucciones base del agente; `user` es una plantilla para el mensaje del usuario. |
| is_draft | No (`false`) | Si está activo, se guarda como borrador sin publicar. |
| is_active | No (`true`) | Desactívalo para ocultar el prompt sin borrarlo. |
| version | No (`1`) | Versión publicada. Se incrementa al publicar cambios. |
| description | No | Explicación breve del propósito del prompt (máx. 4000). |
| tools | No (lista vacía) | Nombres de herramientas que el prompt puede mencionar o necesitar (máx. 100 caracteres cada una). |
| variables | No (lista vacía) | Nombres de variables de la plantilla. Solo letras, números y `_`, sin empezar por número. |
| template_content | No (vacío) | Contenido completo de la plantilla en formato libre (máx. 1 000 000). |
| system_prompt | No (vacío) | Texto del system prompt si no se usa `prompt_sections`. |
| user_prompt_template | No (vacío) | Plantilla del mensaje de usuario, con variables entre llaves. |
| output_schema_json | No (`null`) | JSON Schema que debe cumplir la respuesta del modelo. Déjalo vacío si no necesitas salida estructurada. |
| prompt_sections | No | Secciones estructuradas del prompt (ver tabla siguiente). |

### prompt_sections

| Sección | Tooltip |
|---|---|
| title | Título del prompt en el documento generado. |
| role | Quién es el agente: su identidad y función. |
| objective | Qué debe conseguir el agente. |
| context_rule | Reglas sobre el contexto: qué tener en cuenta, qué no inventar y cómo actuar ante la falta de datos. |
| style_rule | Tono, idioma, formato y estructura de la respuesta. |
| domain_rules | Reglas de dominio y restricciones (seguridad, alcance, límites de acción). |
| technical_summary | Resumen técnico del caso o del sistema. |
| affected_components | Componentes, módulos o servicios afectados. |
| estimation | Criterios o referencias para estimar esfuerzo. |
| risks | Riesgos conocidos y cómo mitigarlos. |
| example_input | Ejemplo de entrada que recibirá el agente. |
| example_output | Ejemplo de salida esperada. |
| user_instruction | Instrucción concreta que se añade al uso del prompt. |
| client_description | Descripción del cliente o del contexto de negocio. |
| architecture_context | Arquitectura de referencia del sistema. |
| legacy_system | Descripción del sistema legado, si aplica. |
| legacy_user | Usuarios del sistema legado, si aplica. |
| legacy_documentation | Documentación disponible del sistema legado. |

## Agente

**Obligatorios:** `name` (1–100) y `role` (1–50).

| Campo | Obligatorio | Tooltip |
|---|---|---|
| name | **Sí** | Nombre del agente que verá el usuario en el chat. |
| role | **Sí** | Rol corto del agente (p. ej. `QA`, `Analista`). Máx. 50 caracteres. |
| description | No | Resumen de lo que hace el agente, para elegirlo en un proyecto. |
| is_draft | No (`false`) | Guarda cambios sin publicar la versión activa. |
| template_content | No (vacío) | Contenido completo de la definición del agente, en formato libre. |
| prompt_id | No (`null`) | System prompt que usará el agente. Debe estar asignado al proyecto. |
| tools | No (lista vacía) | Herramientas que el agente puede usar (máx. 100 caracteres cada una). |
| allowed_mcp_ids | No (lista vacía) | Servidores MCP que el agente puede invocar. Deben estar asignados al proyecto. |
| mcp_tools_json | No (`{}`) | Herramientas concretas por cada MCP de `allowed_mcp_ids`. Las claves deben coincidir exactamente con esos MCP. |
| requires_approval | No (`false`) | Si es `true`, el agente pide confirmación antes de actuar. |
| temperature | No (`0.2`, 0–2) | Creatividad de la respuesta. Valores bajos (0–0.3) son más deterministas; útil para pruebas. |
| max_tokens | No (`4096`, 1–32000) | Longitud máxima de la respuesta. |
| routing_instructions | No (máx. 20000) | Cuándo debe elegirse este agente frente a otros. |
| response_template | No (máx. 100000) | Plantilla de formato que debe seguir la respuesta. |
| response_template_name | No (máx. 255) | Nombre de la plantilla de respuesta. |
| agent_sections | No | Secciones estructuradas del agente (ver tabla siguiente). |

### agent_sections

| Sección | Tooltip |
|---|---|
| technical_role | Función técnica del agente. |
| objective | Objetivo principal. |
| stack | Tecnologías con las que trabaja el agente. |
| architecture | Arquitectura que debe respetar. |
| standards | Estándares y convenciones a seguir. |
| analysis | Cómo debe analizar la petición antes de actuar. |
| planning | Cómo debe planificar el trabajo. |
| implementation | Cómo debe ejecutar o generar el resultado. |
| verification | Cómo debe comprobar su resultado. |
| do | Acciones que sí debe hacer. |
| dont | Acciones que no debe hacer. |
| human_in_the_loop | Cuándo debe pedir confirmación al usuario. |
| change_summary | Formato del resumen de cambios. |
| verification_results | Formato de los resultados de verificación. |
| next_steps | Formato de los siguientes pasos propuestos. |

## Skill

**Obligatorios:** `name` (1–64, minúsculas, números y guiones, p. ej. `ext-rag-check`), `format` (`agent_skill`, `copilot_instructions` o `generic_instructions`), `entrypoint` (archivo principal, p. ej. `SKILL.md`) y `files` (diccionario ruta → contenido, máx. 64 archivos).

| Campo | Obligatorio | Tooltip |
|---|---|---|
| name | **Sí** | Identificador de la skill: minúsculas, números y guiones. No puede repetirse. |
| format | **Sí** | Formato del paquete. Para SKILL.md usa `agent_skill`. |
| entrypoint | **Sí** | Archivo que se carga primero. Para `agent_skill` debe ser `SKILL.md`. |
| files | **Sí** | Archivos de la skill: clave = ruta relativa, valor = contenido. Sin barras invertidas ni `:` en las rutas. |
| title | No (por defecto, el `name`) | Título legible de la skill. |
| description | No | Cuándo debe activarse la skill. Es lo que el agente lee para decidir usarla. |
| license | No (`MIT`) | Licencia del contenido. |
| compatibility | No | Requisitos o versiones con las que funciona. |
| tools | No (lista vacía) | Herramientas que la skill puede usar (máx. 100 caracteres cada una). |
| allowed_mcp_ids | No (lista vacía) | MCP que la skill puede usar. |
| mcp_tools_json | No (`{}`) | Herramientas por MCP. Las claves deben coincidir con `allowed_mcp_ids`. |
| is_draft | No (`false`) | Si es `false`, la skill debe tener al menos una sección rellena. |
| template_content | No (vacío) | Contenido de la plantilla; el backend lo regenera a partir de las secciones. |
| skill_sections | No | Secciones del procedimiento (ver tabla siguiente). |
| install_command | No (vacío) | Comando para instalar dependencias de la skill (máx. 2048). |
| is_active | No (`true`) | Desactívala para no usarla sin borrarla. |

### skill_sections

| Sección | Tooltip |
|---|---|
| use_case_1 | Primer caso de uso en el que activar la skill. |
| use_case_2 | Segundo caso de uso. |
| exclusions | Casos en los que no debe usarse. |
| references | Documentos o enlaces de referencia. |
| assets | Recursos o plantillas que acompañan la skill. |
| scripts | Scripts que ejecuta o sugiere la skill. |
| inspection | Cómo inspeccionar el estado antes de actuar. |
| model_generation | Pasos de generación de modelos (si aplica). |
| schema_generation | Pasos de generación de esquemas (si aplica). |
| router_generation | Pasos de generación de rutas o endpoints (si aplica). |
| registration | Cómo registrar o exponer lo generado. |
| testing | Pruebas a ejecutar. |
| validation | Criterios de validación. |
| type_quality | Criterios de calidad de tipos. |
| sensitive_quality | Criterios para datos sensibles. |
| test_quality | Criterios de calidad de las pruebas. |

## Servidor MCP

**Obligatorios:** `name` (1–1024), `transport_type` (`stdio`, `sse` o `streamable-http`) y `command_or_url`.

| Campo | Obligatorio | Tooltip |
|---|---|---|
| name | **Sí** | Nombre del servidor MCP. |
| transport_type | **Sí** | Cómo se comunica: `stdio` para procesos locales; `sse` o `streamable-http` para servidores remotos. |
| command_or_url | **Sí** | Comando a ejecutar (stdio) o URL completa HTTP/HTTPS sin credenciales (remoto). |
| description | No | Para qué sirve el servidor. |
| deployment_type | No (`local` si es stdio, `remote` si no) | Si el servidor corre en tu equipo o en un servicio remoto. |
| registry_id | No | Entrada del catálogo MCP de la que procede. |
| install_command | No | Comando de instalación previo. |
| args_json | No (lista vacía) | Argumentos que se pasan al comando. |
| env_vars_json | No (`{}`) | Variables de entorno. No guardes secretos aquí; en la extensión se gestionan localmente. |
| enabled_tools_json | No (lista vacía) | Herramientas del servidor que se habilitan. Vacío = todas. |
| headers_json | No (`{}`) | Cabeceras HTTP para servidores remotos. No pueden contener saltos de línea. |
| is_draft | No (`false`) | Guarda sin publicar. |
| is_active | No (`true`) | Desactiva el servidor sin eliminarlo. |

## Proyecto

**Obligatorio:** `name` (1–200, no puede estar vacío).

| Campo | Obligatorio | Tooltip |
|---|---|---|
| name | **Sí** | Nombre del proyecto. |
| description | No | Objetivo del proyecto. |
| is_draft | No (`false`) | Guarda sin publicar. Con `false`, se validan todas las asignaciones. |
| execution_target | No (`client`) | `client` ejecuta en la extensión de VS Code; `backend` ejecuta en el servidor. |
| response_output_dir | No | Carpeta relativa dentro del proyecto donde se guardan las respuestas. No puede ser absoluta ni usar `..`, ni empezar por `.argos`. |
| system_prompt_id | No | Prompt SYSTEM del proyecto. Debe estar en `prompt_ids`. |
| prompt_ids | No | Prompts disponibles en el proyecto. |
| agents | No | Agentes asignados, con su configuración (ver tabla siguiente). |
| skill_ids | No | Skills disponibles en el proyecto. Los agentes solo pueden usar las aquí asignadas. |
| allowed_mcp_ids | No | MCP disponibles en el proyecto. |
| mcp_tools_json | No | Herramientas por MCP. Las claves deben coincidir con `allowed_mcp_ids`. |
| provider_kinds | No | Proveedores de IA permitidos en el proyecto. |

### Asignación de agente (`agents[]`)

| Campo | Obligatorio | Tooltip |
|---|---|---|
| agent_id | **Sí** | Agente que se asigna al proyecto. |
| prompt_id | No | Prompt concreto de este agente en el proyecto. Debe estar en `prompt_ids`. |
| temperature | No (`0.2`) | Sobrescribe la temperatura del agente en este proyecto. |
| max_tokens | No (`4096`) | Sobrescribe el máximo de tokens en este proyecto. |
| skill_ids | No | Skills de este agente. Deben estar en `skill_ids` del proyecto. |
| allowed_mcp_ids | No | MCP de este agente. Deben estar en `allowed_mcp_ids` del proyecto. |
| mcp_tools_json | No | Herramientas por MCP de este agente. |
| parent_agent_ids | No | Agentes padre que le pasan trabajo. No puede ser él mismo. |

## Notas para el paquete de prueba

- `prompt.json` y `agent.json` ya usan solo campos válidos. Los UUID (`prompt_id`, `allowed_mcp_ids`) se rellenan en la UI.
- Los `SKILL.md` aún no son un payload completo: falta envolverlos con `name`, `format: "agent_skill"`, `entrypoint: "SKILL.md"` y `files: { "SKILL.md": "<contenido>" }`.
