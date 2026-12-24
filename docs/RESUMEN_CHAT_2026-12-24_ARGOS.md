# Resumen del chat: gestión de recursos en Argos

Resumen de las solicitudes, decisiones y cambios tratados en esta conversación.
Las verificaciones y los datos del entorno se refieren al momento en que se
realizaron, no necesariamente a su estado actual.

## Agentes, proyectos y MCP

- Se retiró la selección de servidores MCP de la configuración estándar de
  agentes: los MCP se seleccionan en cada proyecto.
- Los MCP son opcionales para un proyecto, salvo que una skill asignada requiera
  alguno.
- Se mejoró la visibilidad del botón de configuración del catálogo MCP,
  manteniendo accesibles las acciones en distintos tamaños de pantalla.

## Prompts y formularios

- Se separaron los prompts de sistema y de usuario como recursos independientes.
  El prompt de sistema se asigna al proyecto y el de usuario al agente, con
  posibilidad de sustitución en el proyecto.
- El formulario permite seleccionar el tipo y muestra los campos
  correspondientes. Se retiraron las referencias a «system» y «user» de las
  etiquetas solicitadas, manteniendo la elección del tipo.
- Las secciones de prompts y skills se hicieron desplegables. Las cabeceras de
  las modales permanecen visibles durante el desplazamiento.
- Se retiró de los agentes el campo «Contenido anterior conservado» de la
  interfaz y del esquema de secciones. Una migración limpió esa información de
  los agentes y sus historiales y añadió una restricción para impedir su uso.
- En el procedimiento paso a paso de las skills se corrigió la numeración de
  los campos para que sea correlativa del 1 al 7.

## Borradores y publicaciones

- Se unificaron los botones «Guardar como borrador» y «Publicar» en los
  formularios correspondientes. Los campos mínimos se validan y se muestra un
  mensaje cuando falta información.
- Se acordó permitir la **publicación directa**, sin exigir guardar previamente
  un borrador. Una publicación activa y un borrador posterior se mantienen
  separados hasta publicar los cambios.
- La publicación conjunta de un flujo con su proyecto y de documentos con su
  corpus requiere confirmación. Se añadieron controles de concurrencia para
  evitar sobrescribir cambios no conocidos.
- «Ver publicaciones» funciona como interruptor para mostrar u ocultar el
  historial. Se ajustaron su alineación y estilo.
- Los estados se distinguen con texto y color: verde para publicación y ámbar
  para borrador. Cuando hay una publicación activa y un borrador pendiente se
  indican ambos; el estado inactivo se conserva por separado.

### Mínimos para guardar borradores

- **Agente:** nombre y tipo; el tipo tiene un valor inicial.
- **Prompt:** nombre, identificador y tipo; el tipo tiene un valor inicial.
- **Skill:** nombre válido, formato y archivo principal compatible; los dos
  últimos tienen valores iniciales.
- **Proyecto:** nombre.
- **MCP:** nombre, transporte y comando o URL válida.
- **Flujo:** nombre, agente principal y al menos un paso con nombre y agente.
- **Conocimiento:** ámbito autorizado y archivo Markdown o TXT UTF-8 no vacío,
  de hasta 2 MiB.

Los campos opcionales que se rellenen también deben cumplir sus validaciones;
publicar puede requerir información adicional.

## Apariencia

- Se cambió la marca de la página principal a «Argos Delivery Control» y se
  incorporó el icono de Argos proporcionado.
- Se añadieron los fondos facilitados para los temas claro y oscuro.
- Se mejoró el contraste de los bordes en el tema claro y se retiró la etiqueta
  «Fase 3», que identificaba una etapa de desarrollo.

## Limpieza de datos y papelera

- A petición expresa del usuario, se eliminaron de la base de datos del backend
  los proyectos, agentes, prompts y skills, junto con sus historiales de
  publicación y versiones. Se comprobó entonces que los cuatro tipos estaban
  vacíos y se conservaron los 18 servidores MCP existentes.
- Se añadió selección múltiple para agentes, prompts, skills y proyectos.
  Los tres primeros se mueven a la papelera; los proyectos se eliminan
  directamente.
- Se añadió «Vaciar papelera» para la sección abierta. La operación solicita
  confirmación, elimina los elementos que no estén vinculados y sus historiales,
  y conserva los referenciados indicando el motivo. Se respetan los permisos.

## Verificación y despliegue

- Se ejecutaron pruebas dirigidas de formularios, publicación, papelera y
  selección múltiple, además de comprobaciones TypeScript y ESLint focalizadas.
  Las pruebas de backend para la papelera se realizaron con PostgreSQL aislado.
- En una ejecución completa anterior de las pruebas web quedaron dos fallos no
  relacionados con los indicadores de publicación: una expectativa sobre la
  configuración de modelos de agentes y una prueba de ruta de modelos. No se
  comprobó en este resumen si siguen presentes.
- Los cambios de interfaz se desplegaron mediante reconstrucción y reinicio
  exclusivo de la web tras la autorización específica del usuario. Tras el
  último despliegue se comprobó que la página de acceso respondía.

## Cuestión anotada durante la conversación

Se observó una incompatibilidad previa del chat de la extensión VS Code: los
bundles actuales no incluyen selección de modelo. La conversación no aporta
una verificación posterior de su resolución.
