# Manual de usuario: web y extensión de VS Code

Este manual describe el uso local de AI Delivery Control Plane. La aplicación
permite configurar agentes y modelos, analizar tickets, revisar propuestas y
aprobar pasos antes de continuar. La web y la extensión pueden compartir el
mismo backend y su configuración.

## 1. Antes de empezar

Necesitas:

- Docker Desktop o Docker Engine con Compose, iniciado.
- Node.js 20.9 o posterior y npm, para ejecutar la web o generar la extensión.
- VS Code 1.95 o posterior, para usar la extensión.
- Un proveedor LLM configurado y accesible para las ejecuciones del backend.
  Para el modo local de la extensión necesitas Ollama y un modelo descargado.

La configuración incluida es **solo para desarrollo**. Las credenciales de
base de datos son públicas, y los puertos del backend y de
PostgreSQL están publicados en el equipo. No expongas esta instalación a
internet ni uses información confidencial en ella.

### 1.1. Iniciar el backend

Abre PowerShell en la raíz del proyecto. Si ya existe `.env`, consérvalo y
revísalo en lugar de sobrescribirlo:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build
docker compose ps
```

Espera a que `db` figure como `healthy` y `backend` esté en ejecución. Puedes
consultar el estado y los logs:

```powershell
docker compose logs --tail 100 backend
```

- Backend: <http://127.0.0.1:8001>
- Estado de la API: <http://127.0.0.1:8001/api/v1/health>
- Documentación de la API: <http://127.0.0.1:8001/docs>

Al arrancar se aplican las migraciones y se crean las configuraciones iniciales
si aún no existen. El seed no restaura automáticamente configuraciones que se
hayan modificado o eliminado.

### 1.2. Configurar un modelo para el backend

Elige un proveedor y configura su clave en `.env`, por ejemplo `GROQ_API_KEY`
para Groq o `GEMINI_API_KEY` para Gemini. No incluyas claves en tickets,
documentos ni archivos versionados. Después de cambiar `.env`, recrea el
contenedor para que reciba los nuevos valores:

```powershell
docker compose up -d --no-deps --force-recreate backend
```

Las configuraciones iniciales incluyen modelos de Groq, Gemini y Ollama; los
agentes iniciales usan Groq. Para usar otro modelo, asígnalo a cada agente que
lo necesite desde la web o la extensión. Si usas Ollama con el backend Docker,
el valor de ejemplo `OLLAMA_API_BASE` apunta a
`http://host.docker.internal:11434`; Ollama debe estar ejecutándose en el
equipo anfitrión y tener el modelo correspondiente descargado.

Las llamadas a proveedores externos durante las ejecuciones pueden
consumir cuota o generar costes. Revisa las condiciones de tu proveedor.

## 2. Usar la web

### 2.1. Iniciar la aplicación y acceder

En la raíz del proyecto, inicia el panel y sus dependencias en Docker:

```powershell
docker compose up --build -d
```

Abre <http://localhost:3000/login> e inicia sesión con una cuenta real creada
por un administrador. No hay cuentas de demostración preconfiguradas.

El contenedor web escucha en localhost; el puerto se configura mediante
`WEB_PORT` en `.env`. La web guarda el JWT en una cookie `HttpOnly`; al
cerrar sesión elimina la cookie, pero el token sigue siendo válido en el backend
hasta que caduque.

Si el administrador ha configurado Google, Microsoft u otro proveedor OIDC,
primero accede con tu cuenta local activada y entra en **Mi cuenta**.
Pulsa **Vincular** junto al proveedor y completa el acceso en su página.
Después podrás usar **Continuar con** ese proveedor en el login. En la misma
sección puedes desvincularlo; esto cierra las sesiones locales y tendrás que
iniciar sesión de nuevo. La configuración de proveedores está en el README.

### Administrar proveedores de identidad

Solo los administradores ven **Proveedores de identidad** en la navegación.
Pulsa **Añadir IdP** para registrar Microsoft Entra ID, Keycloak, Okta u otro
proveedor **OpenID Connect**; no se admiten proveedores solo OAuth, como GitHub.
Indica un identificador único, nombre visible, issuer HTTPS sin `/` final,
ID y secreto del cliente, y el método de autenticación del cliente.
Registra en el IdP la URI de redirección que muestra la pantalla; procede de
`SSO_REDIRECT_URI` y debe configurarse en el backend antes de guardar.
Se requieren PKCE S256 y firmas RS256.

Los proveedores nuevos se guardan en la base de datos de identidad y se usan
sin reiniciar el backend, también desde el login de VS Code. Al editar, deja
vacío el secreto para conservarlo. El identificador y el issuer no cambian,
para proteger las identidades vinculadas. Puedes desactivar el proveedor:
impide nuevos accesos, pero no revoca sesiones existentes ni borra vinculaciones.
La opción de confiar en `email` sin `email_verified` solo debe activarse si el
IdP garantiza el correo verificado, pues permite vincular cuentas existentes.

Los proveedores de `SSO_PROVIDERS_JSON`, como Google, se conservan y aparecen
como solo lectura; se modifican en el entorno. No se permiten identificadores
ni issuers duplicados. Los secretos nuevos se cifran en la base de datos con
una clave derivada de `JWT_SECRET_KEY` y no se devuelven a los clientes.
Cambiar esa clave requiere volver a configurar los secretos de los IdP.
Antes de desplegar, aplica `python -m alembic -c identity-alembic.ini upgrade head`
desde el backend para crear la tabla de proveedores.

### 2.2. Configurar modelos

En **Modelos IA** puedes consultar, añadir, editar y eliminar configuraciones.

1. Pulsa **Añadir modelo** o **Editar**.
2. Indica nombre, proveedor, identificador, temperatura y máximo de tokens.
   El identificador debe corresponder al proveedor, por ejemplo
   `groq/llama-3.3-70b-versatile`.
3. Pulsa **Guardar modelo**.
4. En **Agentes**, asigna el modelo a los agentes que deban utilizarlo.
   Marcarlo como predeterminado no cambia por sí solo sus asignaciones.

Eliminar un modelo que aún está referenciado por un agente puede ser rechazado.

### 2.3. Editar y versionar prompts

#### Publicación de versiones

Proyectos, agentes, prompts, skills y servidores MCP usan el mismo ciclo:

1. **Publicar** crea la primera versión activa directamente desde el formulario.
   Si guardas inicialmente como borrador, aún no existe una publicación utilizable.
2. **Modificar** carga el borrador pendiente si existe; en otro caso, carga
   una copia de la publicación activa.
3. **Guardar borrador** prepara la siguiente versión (por ejemplo, v2 a partir
   de v1). Guardar más cambios mantiene ese mismo número de borrador.
   La publicación v1 continúa utilizándose en ejecuciones y descargas.
4. **Publicar** en el formulario guarda y activa directamente los cambios.
   También puedes usar **Publicar v2** en la tarjeta si hay un borrador.
   La versión anterior se conserva en el historial.

Para guardar un borrador se requiere como mínimo:

- Agente: nombre y tipo de agente (seleccionado inicialmente).
- Prompt: nombre, identificador y tipo (seleccionado inicialmente).
- Skill: nombre válido, formato y archivo principal compatible; estos dos últimos tienen valores iniciales.
- Proyecto: nombre.
- Servidor MCP: nombre, transporte y comando o URL válida; el transporte tiene un valor inicial.
- Flujo: nombre, agente principal y al menos un paso con nombre y agente asignado.
- Documento de conocimiento: ámbito autorizado y archivo UTF-8 no vacío, `.md` o `.txt`, de hasta 2 MiB.

Los valores opcionales que se rellenen también deben ser válidos. La publicación
puede exigir datos adicionales, como instrucciones para prompts y skills.
En proyectos, agentes, prompts y skills, el verde identifica una publicación y
el ámbar un borrador. Si una publicación tiene cambios pendientes, se muestran
ambos estados: la versión publicada sigue activa hasta publicar el borrador.

El interruptor **Ver publicaciones** muestra u oculta los números y las fechas
del historial. En agentes y prompts, **Versiones** también permite abrir una
publicación anterior para preparar cambios, sin reactivarla automáticamente. Un conflicto concurrente
se muestra como error; vuelve a abrir el recurso antes de continuar.
Los IDs, permisos y referencias del recurso se mantienen al publicar.
Los modelos de IA no se incluyen en este ciclo.
Las asignaciones estándar de skills a un agente se aplican al publicar el
borrador del agente, no en el momento de asignar o retirar la skill.

En **Skills**, abre cada sección de la tarjeta para editar sus datos,
instrucciones, archivos o requisitos MCP. Los antiguos campos de contenido,
metadatos y descripción conservados se han retirado: las instrucciones
aprovechables se incorporan a campos estructurados que estén vacíos, sin
sobrescribir los ya completados. La limpieza también afecta a borradores y
versiones publicadas anteriores.

En **Prompts**, selecciona **SYSTEM** o **USER** al crear el recurso; se
mostrarán las secciones correspondientes para editar sus instrucciones. El tipo no se puede
cambiar después de crear el recurso. Pulsa **Guardar borrador** para conservar
los cambios sin activarlos.

En cada proyecto, añade los prompts necesarios y selecciona un SYSTEM común.
Cada agente puede tener un USER estándar y otro específico para el proyecto.
Si un proyecto migrado tenía varios prompts SYSTEM posibles, selecciona el
común manualmente antes de ejecutar sus agentes.

Publica desde la tarjeta cuando el prompt esté listo. Los agentes que lo
referencian usan la nueva publicación sin cambiar el ID del prompt. También
puedes crear otra plantilla independiente; un prompt utilizado por un agente
puede estar protegido frente al borrado.

### 2.4. Configurar servidores MCP

En **Servidores MCP**, usa **Añadir servidor** o **Editar** para configurar:

- Nombre y transporte `stdio` o `sse`.
- Comando o URL, argumentos en formato JSON y herramientas habilitadas.
- Variables de entorno y estado activo.

Los valores existentes se muestran enmascarados, pero el backend los almacena
en texto plano y son compartidos por usuarios autenticados. No guardes ahí
secretos de producción.

**Descubrir herramientas** se conecta al servidor y, para `stdio`, ejecuta su
comando en el backend. Las herramientas descubiertas se preparan en el borrador;
revisa y publica la lista antes de utilizarla. Acepta solo servidores de confianza.
Para que un agente pueda usarlas, asigna el servidor en
**Agentes**.

El servidor de ejemplo usa `/workspace` dentro del contenedor: no es tu
carpeta local y está vacío salvo que configures un montaje deliberadamente. Su
primera ejecución puede descargar el paquete npm correspondiente.

### 2.5. Configurar agentes

El nombre debe ser único entre todos los tipos de agente, incluidos los que
están en la papelera. Si aparece **Ya existe un agente con ese nombre**, usa
otro nombre o modifica el agente existente; cambiar el tipo no permite
duplicar su nombre.

En **Agentes**, cada tarjeta permite seleccionar el modelo, un prompt activo,
los servidores MCP permitidos, la **temperatura** y el **máximo de tokens**, y si **Requiere aprobación humana**. Guarda la
el borrador después de hacer cambios y publícalo desde la tarjeta cuando esté listo.
La configuración publicada es compartida y se consulta
cuando el flujo carga cada agente; no es una selección privada por ejecución.

Por defecto, el arquitecto y el developer requieren aprobaciones separadas. Si
eliminas un agente, los flujos que necesiten su rol pueden fallar.

#### Plantilla de respuesta Markdown

En un agente de tipo **Subagente tipo 1** puedes subir una plantilla opcional
`.md`, en UTF-8 y de hasta 100000 bytes, desde **Formato de respuesta**.
El nombre y el contenido se guardan en la versión del agente; puedes sustituir
o quitar la plantilla y publicar una nueva versión.

En **Proyectos**, configura **Carpeta para respuestas Markdown** con una ruta
relativa al proyecto, por ejemplo `docs/respuestas` (no se admite `.argos`).
Al crear o modificar un proyecto, despliega las secciones del formulario para
editar sus datos y asignaciones; inicialmente aparecen cerradas.
Descarga e instala de nuevo el proyecto en VS Code después de cambiar la
plantilla o la configuración compartida. En el panel de proyectos de la
extensión eliges esa carpeta antes de instalar el proyecto.

En el chat local de la extensión, los subagentes tipo 1 con plantilla reciben
su contenido como formato y cada respuesta se guarda en esa carpeta como
`respuesta-<id-del-agente>.v1.md`, `.v2.md`, etc., sin sobrescribir respuestas
anteriores. El modelo genera el contenido, por lo que debes revisar que respete
la plantilla. Sin plantilla, el chat conserva su comportamiento anterior.

### Flujos de proyecto

Los MCP son opcionales en los proyectos. Si una skill asignada a un agente
requiere un servidor MCP o sus herramientas, añádelos al proyecto antes de
guardar o publicar esa asignación.

En **Proyectos**, asigna primero los agentes al proyecto y pulsa **Flujos**.
Cada agente asignado muestra **temperatura** y **máximo de tokens** en su
configuración de proyecto. Al añadirlo se usan 0.2 y 4096 por defecto, y puedes
cambiarlos solo para ese proyecto.
Puedes crear pasos, elegir uno o varios agentes por paso y definir transiciones
con condiciones en lenguaje natural. Elige también el agente principal y el
paso inicial. Los cambios se guardan por proyecto; si otra persona modifica el
flujo al mismo tiempo, vuelve a cargarlo antes de guardar. Los cambios de flujos
se incluyen en el borrador del proyecto junto con sus asignaciones. Publica el
proyecto para sustituir las definiciones activas.
**Guardar y publicar proyecto** guarda el flujo y, previa confirmación, publica
todos los cambios pendientes del proyecto. Si falla la publicación, el flujo
guardado permanece en el borrador.

Esta pantalla guarda únicamente la definición. **La ejecución de estos flujos
en VS Code, la reanudación, las aprobaciones y los agentes en paralelo todavía
no están implementados.**
La extensión descarga las definiciones, pero después de instalar muestra solo
el chat; los flujos se consultan y configuran en el panel web.

La descarga guarda en `.argos/bundle.json` la configuración autorizada y los
fragmentos de conocimiento del proyecto. El chat consulta esos fragmentos por
coincidencia de palabras y respeta su ámbito de agente; no es búsqueda semántica.
La copia puede contener información sensible: no la subas a control de versiones
y elimínala cuando corresponda. Para actualizarla, elimina el proyecto local y
vuelve a descargarlo; también se borrarán los prompts modificados localmente.
Puedes eliminar el proyecto mediante **AI Delivery: Eliminar proyecto local**
en la paleta de comandos; las respuestas Markdown se conservan.
Los pesos de modelos, credenciales y conexiones MCP no se descargan. El chat usa los
proveedores asignados al proyecto (Genkit: Google AI Studio, Vertex AI con
`GOOGLE_CLOUD_PROJECT` en `.env`, OpenAI, Anthropic, Amazon Bedrock con `AWS_REGION` en `.env`,
Microsoft Foundry con `AZURE_AI_PROJECT_ENDPOINT` en `.env`, Ollama y el resto del catálogo).
Microsoft Copilot usa el Copilot SDK de microsoft/copilot-sdk, igual que GitHub Copilot. La ejecución local de MCP
sigue pendiente.

La temperatura del agente se envía a los proveedores compatibles. La restricción solo aplica al proveedor
**Anthropic** (`anthropic`): con él no se envía y el chat muestra «La temperatura no es configurable para este
modelo de Anthropic». Los demás proveedores la reciben, incluidos los modelos Claude servidos por otros
proveedores como OpenRouter.

### 2.6. Documentación y búsqueda

En **Knowledge (RAG)**:

1. Selecciona **Proyecto del conocimiento**. Los gestores solo pueden usar sus
   proyectos; los administradores también pueden gestionar el corpus global.
2. Opcionalmente elige un **Agente del conocimiento** asignado al proyecto.
   Los documentos sin agente se comparten dentro del proyecto; la búsqueda de
   un agente recupera esos documentos y los suyos, no los de otros agentes.
3. En **Subir documentación**, elige un archivo `.md` o `.txt` UTF-8 de hasta
   2 MiB y pulsa **Ingerir documento** para añadirlo al borrador del corpus.
4. Puedes añadir o retirar varios documentos antes de **Publicar vN**.
   Se publica el conjunto del ámbito seleccionado, no cada documento por separado.
   **Ingerir y publicar corpus** ingiere el archivo y, previa confirmación,
   publica todos los cambios pendientes de ese ámbito. Si falla la publicación,
   el documento permanece en el borrador.
5. En **Búsqueda semántica**, escribe una consulta y pulsa **Buscar**: se usa
   la versión publicada, no los documentos pendientes.
6. **Eliminar documento** prepara la retirada de sus fragmentos en ese ámbito;
   sigue disponible en la publicación actual hasta publicar el borrador.

Volver a subir un archivo añade fragmentos: no sustituye los anteriores. La
primera ingestión o búsqueda descarga el modelo multilingüe de FastEmbed
(incluye español) y puede tardar más; necesita acceso a la red durante esa
descarga. Después los embeddings se generan localmente.

Los documentos anteriores se conservan en el corpus global, accesible solo a
administradores. Sus vectores incompatibles no se usan hasta pulsar
**Reindexar en multilingüe**. Para asociarlos a un proyecto, selecciona el
**Proyecto de destino para documentos globales** y pulsa **Mover al proyecto**;
revisa y publica los ámbitos afectados para aplicar el traslado.

La API de ejecución admite `project_id` para usar el RAG de ese proyecto. Su
agente Knowledge debe estar asignado y autorizado. Omitirlo conserva el flujo
estándar de los clientes existentes; no selecciona un proyecto automáticamente.

### 2.7. Ejecuciones

El panel web se limita a la configuración. Para lanzar tickets, consultar sus
resultados y gestionar aprobaciones, usa la PWA móvil o la extensión de VS Code.

## 3. Usar la extensión de VS Code

### 3.1. Instalar y abrir

Si ya dispones del archivo `vscode-extension/argos.vsix`,
puedes instalarlo desde la terminal:

```powershell
code --install-extension .\vscode-extension\argos.vsix
```

Si el VSIX no existe, genéralo desde la raíz:

```powershell
cd vscode-extension
npm ci
npm run package
code --install-extension .\argos.vsix
```

Reinicia o recarga VS Code si es necesario. Abre una carpeta local de confianza
y selecciona **AI Delivery** en la barra de actividad. También puedes usar la
paleta de comandos con **AI Delivery: Analizar selección** o **AI Delivery:
Resolver incidencia**. El primer comando prepara un ticket; debes iniciar
la ejecución desde la vista.

### 3.2. Conectar e iniciar sesión

1. Asegúrate de que el backend está iniciado.
2. En la vista **AI Delivery**, pulsa **Configuración** y comprueba
   `argosAgents.backendUrl`, por defecto `http://127.0.0.1:8001`.
3. Pulsa **Iniciar sesión** e introduce tu email y contraseña configurados.

El JWT se guarda en el almacenamiento seguro de VS Code (`SecretStorage`),
separado por origen del backend. **Cerrar sesión** borra la copia local, pero
no revoca el JWT en el servidor antes de su vencimiento.

### 3.3. Enviar contexto y ejecutar

1. Abre un archivo del workspace y selecciona el fragmento relevante.
2. Comprueba en la vista el archivo activo, tamaño de la selección, número de
   diagnósticos y tamaño de `git diff`; usa **Actualizar contexto** si lo
   necesitas. Si Git falla se muestra un aviso y se envía un diff vacío.
3. Escribe el ticket y pulsa **Iniciar ejecución**. Confirma el destino solo
   tras comprobar que el archivo activo, la selección, los errores/avisos y el
   diff no contienen secretos o información que no desees compartir. El
   archivo y diff grandes se truncan; la vista indica cuándo ocurre.
4. Sigue el timeline y utiliza **Aprobar** o **Rechazar** con feedback cuando
   corresponda. **Abrir diseño técnico** muestra el Markdown y su vista previa.

Los selectores de agente y modelo permiten modificar la configuración
**compartida** del backend mediante **Guardar modelo del agente**, con
confirmación. No seleccionan un modelo solo para el ticket actual.

### 3.4. Revisar y aplicar un parche

1. En la propuesta, pulsa **Revisar diff: ...** para abrir la comparación
   nativa entre el archivo y la propuesta.
2. Revisa el cambio y pulsa **Aceptar cambios revisados** únicamente si estás
   conforme. Confirma la operación: se aplicará y **guardará** el archivo,
   incluidos otros cambios pendientes que ya tuviera.
3. Repite la revisión para cada parche que desees aplicar. No se aplican todos
   automáticamente.

Por seguridad, se rechazan rutas fuera del workspace o enlaces que salgan de
él, archivos nuevos que ya existan y bloques de búsqueda inexistentes o
ambiguos. Si el archivo cambia después de abrir la comparación, vuelve a
revisar el diff antes de aceptar.

### 3.5. Modo Offline con Ollama

El modo local funciona en el equipo donde se ejecuta la extensión; no requiere
el backend. Instala y ejecuta Ollama, descarga un modelo compatible y configura
en VS Code:

| Ajuste | Valor predeterminado |
| --- | --- |
| `argosAgents.localOllamaModel` | `qwen2.5-coder:7b` |
| `argosAgents.ollamaUrl` | `http://127.0.0.1:11434` |
| `argosAgents.offline` | `false` |

Por ejemplo, para descargar el modelo predeterminado:

```powershell
ollama pull qwen2.5-coder:7b
```

En la vista marca **Modo Offline (Genkit Local)**, escribe el ticket e inicia la
ejecución. Si el backend no responde, también puedes aceptar el fallback local
que ofrece la extensión. En ambos casos confirma el envío del contexto a
Ollama. El modo local genera un diagnóstico y posibles parches, pero **no**
ejecuta el workflow multiagente, RAG, MCP ni las aprobaciones del servidor. Una
desconexión SSE posterior al inicio no se reenvía automáticamente a Ollama.

## 4. Problemas frecuentes

| Problema | Qué comprobar |
| --- | --- |
| No puedo iniciar sesión | Que el backend esté en marcha, la URL sea correcta y las credenciales coincidan con el usuario existente. Consulta los logs del backend. |
| El modelo falla o devuelve un error de autenticación | Que la clave esté configurada en `.env`, el backend se haya recreado y el modelo asignado corresponda al proveedor. |
| Ollama no responde | Que el servidor esté ejecutándose y que el modelo seleccionado esté descargado. La URL del backend Docker y la de la extensión pueden ser distintas. |
| La búsqueda de conocimiento falla la primera vez | Comprueba la conexión para descargar el modelo FastEmbed y revisa los logs del backend. |
| La ejecución se interrumpe | Consulta su estado e historial en la PWA móvil antes de reintentar para evitar duplicarla. |
| No puedo aplicar un parche | Reabre el diff; comprueba que la ruta está en el workspace, que el archivo no ha cambiado y que el bloque de búsqueda aparece una sola vez. |
| La extensión no aparece | Comprueba la instalación del VSIX, recarga VS Code y busca **AI Delivery** en la barra de actividad o en la paleta de comandos. |

Para detener los contenedores sin borrar el volumen de datos:

```powershell
docker compose down
```

Ejecuta este último comando desde la raíz del proyecto. Si quieres conservar la
base de datos, no añadas `--volumes`.
