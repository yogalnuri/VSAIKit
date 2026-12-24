# Resumen del chat

## 1. Numeración de secciones de agentes

Se corrigió la duplicación de números en el formulario de agentes, donde
aparecían títulos como «3. 1. Rol y Especialidad».

La secuencia resultante es:

1. Configuración de ejecución.
2. Herramientas.
3. Rol y Especialidad.
4. Contexto del Proyecto y Convenciones.
5. Flujo de Trabajo (Workflow).
6. Reglas y Guardrails (Límites).
7. Formato de Respuesta.
8. Agent Routing.

La corrección afecta a la presentación del formulario, sin modificar los
títulos fuente utilizados para generar el contenido del agente.

## 2. Jerarquía de agentes en proyectos

Se investigó el rechazo al guardar proyectos con subagentes. El formulario
permitía añadirlos, pero no configurar sus agentes padre, aunque el backend
validaba esas relaciones.

Se añadió al formulario:

- Selección de agentes padre entre los agentes incluidos en el proyecto.
- Filtrado de padres según el tipo de subagente.
- Envío de las relaciones mediante `parent_agent_ids`.
- Eliminación de referencias a padres retirados del proyecto.

### Regla definitiva acordada

- Los agentes tipo 1 pueden existir en un proyecto sin router y sin padre.
- Si el proyecto incluye un router, los agentes tipo 1 deben vincularse a un
  router del proyecto para ser llamados desde él.
- Los agentes tipo 2 siguen necesitando un padre tipo 1.
- Los routers no pueden tener agentes padre.

Se actualizaron el backend, el formulario y los tests para reflejar esta regla.

## 3. Guardado como borrador ante errores de validación

Se acordó aplicar el mismo comportamiento a **Proyectos, Agentes, Skills y
Prompts**:

1. Al intentar publicar, se realiza la validación correspondiente.
2. Si la publicación se rechaza por un error de validación, el panel intenta
   guardar los cambios como borrador.
3. Solo si ese guardado se confirma, se muestra el aviso:
   «Guardado como borrador. No se puede publicar: …».
4. La versión publicada anterior permanece activa.
5. El borrador no puede publicarse mientras siga incumpliendo las validaciones.

### Límites del comportamiento

- Los borradores admiten configuraciones incompletas, como jerarquías pendientes.
- Siguen requiriendo los datos mínimos del formulario, un formato válido y los
  permisos necesarios.
- Los fallos de conexión, permisos, recursos no disponibles o conflictos de
  versión no activan un reintento automático de escritura.
- Si el guardado del borrador también falla, se informa explícitamente y no se
  anuncia que los cambios se hayan conservado.

### Implementación

- Se creó un mecanismo compartido de guardado alternativo para los cuatro
  adaptadores HTTP.
- Se distinguieron los errores HTTP de validación de otros fallos.
- Los formularios actualizan el listado y muestran el aviso cuando se confirma
  el guardado alternativo.
- Se separaron validaciones de borrador y publicación en proyectos y agentes.
- Se mantuvieron las comprobaciones de permisos y los controles de revisión.
- Se permitió conservar como borrador un proyecto con asignaciones incompletas,
  sin permitir publicar cambios incompatibles con sus flujos.
- Se documentó el comportamiento en el README del panel web.

## 4. Numeración de secciones de prompts

Se corrigió la numeración para que todas las secciones del formulario sigan una
secuencia continua, tanto al crear como al editar.

### Prompts USER

1. Datos generales.
2. Herramientas y variables.
3. Datos dinámicos de entrada.
4. Salida y publicación.

### Prompts SYSTEM

1. Datos generales.
2. Herramientas y variables.
3. Rol y Objetivo.
4. Reglas y Restricciones.
5. Formato de Salida Obligatorio.
6. Ejemplo de Referencia (Few-Shot).
7. Salida y publicación.

Si hay instrucciones o documentación anteriores conservadas, esas secciones
también se numeran y desplazan automáticamente el número de la sección final,
sin saltos ni duplicados.

## 5. Verificaciones realizadas durante el chat

- Numeración de agentes: test enfocado y ESLint correctos. La ejecución inicial
  del archivo completo detectó además un fallo no relacionado en una prueba
  antigua de configuración de agentes.
- Jerarquía de proyectos: 9 tests del backend y 11 del frontend correctos,
  además de TypeScript y ESLint.
- Guardado alternativo: 55 tests del frontend y 40 del backend correctos.
  También pasaron TypeScript, ESLint, la comprobación de dependencias entre
  capas del panel y la revisión de espacios del diff.
- Cuatro casos de integración de persistencia con PostgreSQL quedaron omitidos
  por no disponer de la configuración de bases de datos de pruebas.
- Numeración de prompts: 28 tests correctos, junto con TypeScript y ESLint.

Estos resultados corresponden a las ejecuciones realizadas durante las tareas;
no implican una nueva validación al redactar este resumen.
