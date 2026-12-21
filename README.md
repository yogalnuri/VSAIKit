# AI VS Code Extension

Professional VS Code extension with Clean Architecture, TypeScript, and Genkit AI integration foundation.

## Copilot agent for Argos

Select **Argos Architect & FullStack Agent** in the VS Code Chat agent picker
before requesting work on a development plan. Its workspace definition is in
`.github/agents/argos-architect.agent.md`.

## AI Delivery Control Plane

The repository also contains a Next.js web panel, a FastAPI backend and PostgreSQL 16 with pgvector.
Install Docker with the Compose plugin and start the Docker service. From the
repository root, copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
docker compose up --build -d
```

This is a development configuration: the database uses the example credentials
and the backend and database ports are published on all host interfaces. The web
port is bound to localhost. If changing the database
credentials, update the database service and its healthcheck in
`docker-compose.yml`, the PostgreSQL settings in `.env`, and `DATABASE_URL`
consistently. Replace the example JWT
secret before production use. Configure an LLM provider when needed. Compose passes `.env` to the
backend; startup uses `DATABASE_URL` to migrate and seed the database.

The web is available at `http://127.0.0.1:3000/login`; set `WEB_PORT` in `.env`
to change its host port. The API responds at `http://127.0.0.1:8000/` and its documentation is at
`http://127.0.0.1:8000/docs`. PostgreSQL is exposed on port 5432. To verify the
extension:

```powershell
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dx vector"'
```

Startup applies the Alembic migrations and initializes demo records when the
demo user does not yet exist. To
inspect the tables or apply migrations manually:

```powershell
docker compose exec backend alembic upgrade head
docker compose exec db psql -U postgres -d argos_agents -c "\dt"
```

Alembic enables the `vector` extension if needed; the migration database user
must have permission to create it. SQLAlchemy column defaults are applied by
the ORM, not by direct SQL inserts. The initial migration creates seven
application tables and Alembic's version table. Prompt slug/version pairs must
be unique; the timestamp/version migration will fail without changing data if
an existing database already contains duplicates.

The development seed creates `demo@argos-ai.dev` with the public demo password
`DemoArgos2026!`, three LLM configurations, four prompts, one example MCP server,
and four agents. Once the demo user exists, the seed does not recreate deleted
configuration or overwrite edits. All four agents use
the Groq configuration and their corresponding prompt; no MCP servers are
assigned to them by default. LLM keys must be configured before use. The backend
image provides Node.js and an empty `/workspace` for the example MCP server.
Do not expose this development setup or use the demo account in production.

### Migración de identidad

La autenticación separada se activa mediante `IDENTITY_ENABLED=true` **después**
del corte offline; por defecto sigue activo el login anterior. La base de
identidad contiene contraseñas, roles, grupos y asignaciones, mientras la base
de aplicación conserva recursos e historial. Los UUID de usuarios e historiales
se mantienen, la cuenta demo se copia desactivada y los hashes antiguos se
retiran de la base de aplicación. Los tokens anteriores dejan de ser válidos.

El corte requiere detener **todas** las instancias y workers, y copias de
seguridad restaurables de ambas bases. No se debe ejecutar con la aplicación en
funcionamiento. No hay transacción distribuida: si el corte falla, mantener la
aplicación detenida y corregir el problema y reintentar, o restaurar ambas
bases a partir de sus copias. No volver a arrancar con autenticación legacy
después de completarlo.

1. Configura en `.env` las variables de identidad de `.env.example` con
   credenciales y `JWT_SECRET_KEY` privados. Mantén `IDENTITY_ENABLED=false`
   durante la preparación. El perfil `identity` crea PostgreSQL sin publicar
   su puerto; `IDENTITY_DATABASE_URL` debe apuntar a una base diferente.
2. Con las bases disponibles y la aplicación detenida, crea y comprueba las
   copias de seguridad de las dos bases. Ejecuta:

   ```powershell
   docker compose --profile identity up -d --wait db identity-db
   docker compose run --rm --no-deps backend alembic -c identity-alembic.ini upgrade head
   docker compose run --rm --no-deps backend python -m app.identity.cutover --offline --backup-confirmed --administrator-email ADMIN_EMAIL
   ```

   Sustituye `ADMIN_EMAIL` por un administrador existente si hay usuarios
   reales en la base anterior; su contraseña migrada exigirá renovación al
   entrar. El corte rechaza un administrador inexistente o inactivo cuando hay
   usuarios reales. Si solo existe demo, el correo no crea ninguna cuenta y el
   primer usuario real podrá convertirse en administrador.
3. Cambia `IDENTITY_ENABLED=true` y añade `COMPOSE_PROFILES=identity` en `.env`,
   y recrea el backend y la web con
   `docker compose up -d --force-recreate backend web`. El arranque comprueba
   que ambas bases pertenecen al mismo corte. La creación inicial sin código
   permanece deshabilitada por defecto.

Si solo había demo y se necesita crear el primer administrador sin código,
aisla primero el backend de **todos los clientes no confiables**: el primer
solicitante puede reclamar la administración. Configura temporalmente
`BACKEND_BIND_ADDRESS=127.0.0.1` y accede desde la web local; los clientes
remotos no podrán acceder durante ese periodo. Activa temporalmente
`IDENTITY_ALLOW_INITIAL_ADMINISTRATOR=true`, recrea el backend, crea la cuenta y
desactiva de nuevo esa opción antes de volver a habilitar el acceso remoto y
recrear el backend. La identificación revela si una cuenta espera
activación; se requieren controles de acceso y limitación de intentos antes de
exponer el servicio. Este sistema no está preparado para producción.

### Inicio de sesión único (OIDC)

Los administradores pueden añadir y editar proveedores desde **Proveedores de
identidad** en la web. Los IdP creados allí se guardan en la base de datos de
identidad; sus secretos se cifran usando una clave derivada de `JWT_SECRET_KEY`
y no se devuelven al navegador. Antes de desplegar aplica la migración
`a08_identity_providers` con `python -m alembic -c identity-alembic.ini upgrade head`
desde el backend. Configura primero `SSO_REDIRECT_URI`. Los proveedores de
`SSO_PROVIDERS_JSON` se conservan como solo lectura en la pantalla.
Desactivar un IdP impide nuevos accesos, pero no revoca sesiones existentes.
Cambiar `JWT_SECRET_KEY` requiere volver a configurar los secretos guardados.

Con `IDENTITY_ENABLED=true`, el panel puede utilizar Google, Microsoft Entra ID
y otros proveedores OpenID Connect. Se puede usar SSO en dos momentos:

- **Activación:** en la pantalla de activación de una invitación, el botón del
  proveedor activa la cuenta y crea el vínculo. El correo verificado del
  proveedor debe coincidir con el de la invitación.
- **Inicio de sesión:** si la identidad del proveedor aún no está vinculada, se
  busca una cuenta activa con el mismo correo verificado y se vincula
  automáticamente. Sin correo verificado, el acceso se rechaza.

La vinculación se guarda por `issuer` y `sub`. No hay registro abierto: solo se
accede a cuentas ya invitadas, y no se asignan roles automáticamente.
Desvincular revoca las sesiones locales. Cerrar sesión en el panel no cierra la
sesión del proveedor.

Si un proveedor no envía la claim `email_verified`, el vínculo automático por
correo solo funciona con `"trust_email_claim":true` en su configuración. Esta
opción confía en que el proveedor verifica el correo; actívala solo si lo
compruebas para ese proveedor.

Registra una aplicación web confidencial en cada proveedor y configura
exactamente la misma URI de retorno en el proveedor y en `SSO_REDIRECT_URI`.
Ejemplo para desarrollo local: `http://localhost:3000/api/auth/sso/callback`.
En despliegues remotos usa HTTPS. En `.env`, configura el JSON en una sola
línea, sustituyendo los valores de ejemplo por los datos privados reales:

```dotenv
SSO_REDIRECT_URI="http://localhost:3000/api/auth/sso/callback"
SSO_PROVIDERS_JSON='[{"id":"google","name":"Google","issuer":"https://accounts.google.com","client_id":"GOOGLE_CLIENT_ID","client_secret":"GOOGLE_CLIENT_SECRET"},{"id":"microsoft","name":"Microsoft","issuer":"https://login.microsoftonline.com/TENANT_ID/v2.0","client_id":"MICROSOFT_CLIENT_ID","client_secret":"MICROSOFT_CLIENT_SECRET","pkce_s256_supported":true}]'
```

En Microsoft sustituye `TENANT_ID` por el UUID del directorio. Para cuentas
Microsoft personales utiliza el directorio de consumidores
`9188040d-6c67-4c5b-b112-36a304b66dad`; para permitir tanto cuentas
personales como de una organización, configura dos proveedores con ID y
emisores distintos y un registro de aplicación que admita esos tipos de cuenta.
No se admiten emisores multiinquilino genéricos `common` u `organizations`.
Microsoft admite PKCE S256 aunque no lo anuncia en sus metadatos: la opción
`pkce_s256_supported` confirma esa capacidad. Úsala con otro proveedor solo
tras comprobar que exige y verifica PKCE S256. Por defecto se usa autenticación
`client_secret_basic`; si el proveedor requiere `client_secret_post`, añade
`"token_auth_method":"client_secret_post"` a su configuración.

El inicio de sesión SSO también funciona en la PWA móvil y en la extensión de
VS Code. Ambas usan PKCE S256 y el flujo nativo del backend. La PWA móvil
necesita un origen de bucle local con puerto explícito (por ejemplo
`http://localhost:3001`), y la extensión usa un listener temporal en
`127.0.0.1`. Los orígenes móviles no locales no están admitidos todavía.

La integración exige OIDC con ID tokens firmados RS256, discovery y PKCE S256;
OAuth 2.0 por sí solo no autentica al usuario. Las sesiones SSO no caducan por
la antigüedad de la contraseña local, pero la cuenta local debe estar activa y
activada. No se guardan tokens del proveedor. Conserva los secretos fuera del
repositorio y protege la configuración. Las aplicaciones y credenciales deben
ser facilitadas por el administrador; no vienen incluidas.

Para una instalación de identidad existente, realiza una copia de seguridad
restaurable de su base y aplica la migración de identidad antes de usar SSO:

```powershell
docker compose exec backend alembic -c identity-alembic.ini upgrade head
docker compose up -d --build --no-deps backend web
```

La migración de identidad no se ejecuta automáticamente al arrancar. La
desinstalación de la migración se bloquea mientras existan vinculaciones.

### Invitaciones por correo

Para desarrollo local puedes capturar las invitaciones en Mailpit sin enviarlas
a Internet. Con identidad ya configurada y migrada, arranca con:

```powershell
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d
```

Consulta el buzón en `http://127.0.0.1:8025` y abre desde el mismo equipo el
enlace recibido. Para cambiar el puerto usa `MAILPIT_WEB_PORT` en `.env`; el
enlace usa `WEB_PORT`. Los correos y códigos son accesibles a usuarios y
procesos locales; utiliza exclusivamente datos de desarrollo. Mailpit no
entrega correos reales ni conserva el buzón al recrear su contenedor. No
publiques el buzón ni uses el archivo local en cloud.

El modo se selecciona explícitamente mediante el archivo Compose local, no
por detección automática. El Compose base utiliza `INVITATION_DELIVERY_MODE=smtp`
por defecto y nunca recurre al buzón simulado si falla el envío. Para volver al
envío real, configura `.env` y recrea el backend sin el archivo local:

```powershell
docker compose -f docker-compose.yml up -d --no-deps --force-recreate backend
docker compose -f docker-compose.yml -f docker-compose.local.yml stop mailpit
```

En cloud configura `INVITATION_WEB_URL` con el origen HTTPS del panel accesible para los
destinatarios y los valores `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`,
`SMTP_PASSWORD` y `SMTP_FROM` en `.env`. El servidor SMTP debe admitir STARTTLS
y autenticación. HTTP solo se permite para `localhost` o direcciones de loopback,
exclusivamente para desarrollo. No guardes las credenciales en el repositorio.
El puerto web de Compose se publica solo en localhost: para acceso remoto se
necesita un proxy HTTPS seguro y controles de acceso, además de cerrar primero el
bootstrap inicial. Configura SPF, DKIM y DMARC en el dominio de envío.
Después de cambiar `.env`, recrea el backend con `docker compose up -d
--force-recreate backend` para cargar la nueva configuración.

Al crear una cuenta se envía un enlace de activación y un código alternativo al
correo indicado. La aplicación no devuelve el secreto al administrador: el
enlace usa un fragmento, que no se envía al servidor en la petición de la página.
El destinatario confirma su correo y establece la contraseña. El servidor de
correo puede aceptar un mensaje sin garantizar su entrega; revisa también las
notificaciones de rechazo y spam. Si falta la configuración SMTP, no se crea ni
modifica la cuenta. Si no se confirma el envío por un fallo del servidor, la cuenta queda
creada y se muestra un error: corrige la configuración y usa **Nueva
invitación**. Un reenvío invalida el enlace anterior; **Revocar invitación**
lo invalida sin enviar otro. Un cambio de correo de una cuenta pendiente
también lo invalida y requiere reenviarlo.

Las invitaciones nuevas son de un solo uso y caducan a los 30 minutos. El
control del correo no prueba la identidad del destinatario; para cuentas
privilegiadas verifica su identidad por otro canal. La autenticación multifactor
no está implementada. Las contraseñas
requieren al menos seis caracteres, mayúscula, minúscula, número y carácter
especial no blanco, con un máximo de 72 bytes UTF-8; deben renovarse cada
90 días. Las skills se almacenan como datos y no ejecutan sus scripts.
El conocimiento global carece de aislamiento por grupo: solo los administradores
pueden gestionarlo o consultarlo; las ejecuciones de gestores y developers no
lo utilizan. Las llamadas externas ya iniciadas no pueden revocarse.

### Catálogos de modelos de IA

El backend descarga `https://openrouter.ai/api/v1/models` sin necesitar una
API key y guarda el JSON completo, incluidos los campos desconocidos, en
`llm_model_catalogs.payload` (JSONB). Todos los elementos de `data`, sin filtrar
por fabricante o familia, se incorporan a `llm_model_configs`, con toda la información de cada registro
en `metadata_json`: precios, contexto, modalidades, parámetros y demás campos.
El nombre visible se toma literalmente de `name`, no del identificador `id`.
La identidad del modelo se mantiene por su ID y proveedor, admitiendo nombres
iguales en modelos distintos.
Para ejecutarlos sí debes configurar `OPENROUTER_API_KEY`.

El listado muestra, en este orden: **nombre**, **proveedor** (la parte del `id`
antes del primer `/`), **modalidad** (`architecture.modality`, con `+` sustituido
por comas), **máximo de tokens** (`top_provider.max_completion_tokens`),
**contexto máximo** (`context_length`) y **descripción** completa.
Los límites no se confunden con el `max_tokens` configurable de cada ejecución.
Si el catálogo no declara un valor, se muestra como no indicado.
El proveedor mostrado es el fabricante; el proveedor interno de conexión sigue
siendo `openrouter`, `ollama` o `lmstudio`, sin cambiar el enrutamiento.

Los paths declarados en `endpoints` se guardan en el campo específico
`llm_model_configs.endpoints` (JSONB con una lista de strings) y se exponen en la
API y en **Información → Endpoints almacenados**. También permanecen en el JSON
original. La migración `o29_model_endpoints` rellena el campo desde los datos ya
guardados, sin consultar a los proveedores; el refresco manual lo actualiza
junto a los metadatos. No se inventan endpoints cuando el proveedor no los declara.

Los modelos locales se descubren desde los servidores, no inspeccionando las
carpetas del host:

- **Ollama:** `GET /api/tags` enumera los modelos descargados y `POST /api/show`
  aporta sus detalles y capacidades. Se guardan ambas respuestas. Las referencias
  cloud de Ollama y modelos exclusivamente de embeddings no se ofrecen a agentes.
- **LM Studio:** `GET /api/v1/models` enumera los modelos descargados, aunque no
  estén cargados. Si esa versión de API devuelve 404, se utiliza `/api/v0/models`;
  otros errores no provocan fallback. Se conserva la respuesta completa,
  pero se ofrecen a agentes únicamente los modelos LLM/VLM, no embeddings.
  La generación utiliza su API compatible con OpenAI en `/v1`.

La descarga se realiza únicamente al pulsar **Refrescar modelos** en la sección
**Modelos de IA**, con permisos de administrador. No se consulta al proveedor
al arrancar el backend, periódicamente ni al abrir Agentes. Esa sección lee
exclusivamente los modelos almacenados en la base de datos.
El panel muestra los errores y la última sincronización.
Las fuentes funcionan como un grupo de selección única: el listado paginado
muestra solo la fuente seleccionada y únicamente su botón **Refrescar modelos**
está habilitado. Cambiar de fuente reinicia la página y solo consulta la BBDD.
La opción **Configuraciones manuales** mantiene accesibles los modelos creados
manualmente, sin habilitar ningún refresco externo. `GET /models/page` admite
`source=openrouter|ollama|lmstudio|manual`; sin ese filtro conserva el listado
completo. `GET /models`, utilizado por Agentes, no cambia.
**Información** muestra el JSON completo de cada modelo.
El listado utiliza paginación en el servidor: 25 modelos por página inicialmente,
con opciones de 10, 25, 50 o 100 y controles Anterior/Siguiente. El total incluye
también los modelos locales, manuales y retirados que se conservan.
`GET /api/v1/models/page?page=1&page_size=25` devuelve `items`, `total`, `page`
y `page_size`, contando únicamente recursos visibles para el usuario.
La búsqueda **Buscar por nombre** admite coincidencias parciales sin distinguir
mayúsculas, reinicia la página y filtra dentro de la fuente seleccionada.
`GET /api/v1/models/page` acepta `q` (hasta 200 caracteres) y devuelve `query`;
el filtro se aplica antes de contar y paginar, respetando los permisos.
`GET /api/v1/models` mantiene la lista completa almacenada que leen Agentes,
la PWA y la extensión, sin consultar a los proveedores.
La sincronización conserva UUID, referencias de agentes y preferencias de
generación. Un modelo retirado no se borra: queda no disponible y no se puede
ejecutar ni seleccionar para publicar un agente. Si falla la conexión, se
conserva el último inventario y se muestra el error, sin simular modelos.
Las configuraciones manuales previas no se eliminan.

Los modelos se seleccionan exclusivamente en **Agentes → Modelo preferido**;
prompts y skills no tienen esta preferencia. Los recursos importados siguen
requiriendo los grants de identidad habituales para gestores y developers.
La descarga de catálogos es configuración, no ejecución de IA.

#### Conexión desde Docker a modelos instalados en el host

Configura `.env` con:

```dotenv
OLLAMA_API_BASE="http://host.docker.internal:11434"
LMSTUDIO_API_BASE="http://host.docker.internal:1234"
LMSTUDIO_API_KEY=""
```

En Ollama, configura `OLLAMA_HOST=0.0.0.0:11434` y reinicia su servidor para que
acepte conexiones desde Docker. En LM Studio, inicia el servidor de la sección
Developer, activa **Serve on Local Network** y usa el puerto 1234. Para ejecutar
modelos descargados, activa la carga JIT o carga el modelo antes de utilizarlo.
Si activas autenticación en LM Studio, guarda el token en `LMSTUDIO_API_KEY`.
No publiques estos puertos en Internet; limita el acceso mediante firewall/red
privada. No se descargan pesos ni se arranca ninguna de estas aplicaciones
automáticamente.

Docker Desktop resuelve `host.docker.internal`. En Docker Engine para Linux
puede necesitarse `extra_hosts: ["host.docker.internal:host-gateway"]` en el
servicio backend. Si los servidores están en otros contenedores o en cloud,
utiliza sus nombres DNS/URL privados, no `localhost`, que dentro del backend
apunta al propio contenedor.

Después de cambiar `.env`, recrea el backend para cargar la configuración:

```powershell
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --no-deps --force-recreate backend
```

La migración `m07_model_catalogs` añade los inventarios y metadatos sin cambiar
los IDs de los modelos existentes. Nombre, proveedor e identificador de un modelo
importado se gestionan desde su catálogo; temperatura y máximo de tokens
siguen siendo editables y se conservan al actualizar.
`n18_complete_model_catalog` incorpora los registros antes omitidos desde el
JSON ya almacenado y corrige los nombres, sin descargarlo de nuevo, cambiar UUID
existentes ni borrar modelos retirados. Las descargas posteriores siguen siendo
exclusivamente manuales desde el botón Refrescar modelos.

### Edición de agentes, prompts y skills

El panel web muestra tarjetas con **Modificar** y **Eliminar** y una modal para
**Crear nuevo** o editar. Los administradores pueden crear y eliminar; los
gestores modifican únicamente sus recursos autorizados y los developers leen.
Las modales incluyen los campos de configuración y las secciones Markdown de
las plantillas `.agent.md`, `.prompt.md` y `SKILL.md`. En skills, el backend
genera el archivo principal del paquete desde sus campos estructurados. La plantilla
del agente complementa las instrucciones de sistema del prompt seleccionado;
el backend compone las instrucciones SYSTEM y USER del prompt desde sus campos
estructurados.

En **Agentes** y **Prompts**, el campo **Buscar por nombre** filtra las tarjetas
con coincidencias parciales, sin distinguir mayúsculas y minúsculas. Al vaciarlo
se recupera el listado completo; si no hay coincidencias se muestra un aviso.
La regla de búsqueda está en la capa de aplicación y opera sobre los recursos
ya cargados y autorizados, sin nuevas llamadas HTTP ni cambios en permisos,
versiones o selectores de recursos asociados.

En **Agentes**, los metadatos son nombre, descripción, modelo preferido y
tools. La modal tiene cinco apartados con textos independientes:

1. **Rol y especialidad:** rol técnico y objetivo principal.
2. **Contexto:** stack, arquitectura y estándares obligatorios.
3. **Workflow:** análisis, planificación, implementación y verificación.
4. **Guardrails:** hacer, no hacer y Human-in-the-Loop.
5. **Respuesta:** resumen de cambios, resultado de verificación y siguientes pasos.

Se almacenan en `agent_configs.agent_sections` (JSONB); `tools` almacena los
nombres de herramientas. El backend genera el Markdown `.agent.md` desde esos
datos para mantener una única fuente editable. Los nombres de tools no conceden
permisos: los servidores MCP siguen autorizándose mediante sus referencias y
los grants de identidad. El rol de enrutamiento, el prompt asociado y la
aprobación humana se conservan en **Configuración de ejecución del control plane**.
Para publicar se mantiene el requisito de modelo; el prompt asociado es opcional.
En borrador el modelo puede quedar vacío.

Las instrucciones de agentes se editan únicamente en los apartados indicados.
El contenido anterior conservado se elimina, también de los historiales y
borradores; no se inventan instrucciones para rellenar campos sin información.

#### Versiones de agentes

Cada agente tiene un botón **Versiones** con su historial, fecha, estado y
versión de origen. **Abrir para modificar** carga una copia de la versión
elegida en la modal: no altera la configuración actual hasta guardar.
**Guardar borrador** prepara la siguiente versión correlativa (por ejemplo,
editar v1 cuando la publicación actual es v4 prepara v5, no v2).
Los guardados sucesivos conservan el mismo borrador. La última publicación
sigue activa hasta pulsar **Publicar vN**; solo entonces se sustituye.

Los agentes existentes empiezan en v1. Los snapshots de `agent_versions`
conservan los metadatos, los quince subpuntos, el Markdown y las referencias
de configuración. No hay operaciones para sobrescribir versiones históricas.
Se mantiene el UUID del agente, sus grants y asignaciones. Si un recurso
referenciado ya no existe o no está autorizado, debe sustituirse antes de
publicar. Los cambios no publicados no se descargan ni ejecutan.
Un cambio concurrente se comunica con HTTP 409, sin sobrescribir el trabajo
de otro usuario.

El historial se conserva al mover el agente a la papelera y restaurarlo.
Al eliminar definitivamente el agente tras los 15 días se elimina también
su historial. La purga de un prompt referenciado genera una nueva versión
borrador del agente, conservando las versiones previas.

En agentes, prompts, skills y proyectos se pueden seleccionar varios elementos
y eliminarlos conjuntamente. Los tres primeros van a la papelera; los proyectos
se eliminan directamente con sus asignaciones. Los administradores pueden
vaciar la papelera de la sección mostrada, previa confirmación: se eliminan sus
historiales y se conservan los elementos aún referenciados, indicando el motivo.
Los elementos caducados que sigan bloqueados no se pueden restaurar, pero
permanecen visibles hasta que se retiren sus referencias y se eliminen.

#### Plantilla y versiones de prompts

La modal de **Prompts** permite editar nombre, slug, descripción, tools y
variables, además de cinco apartados con textos independientes:

1. **Rol y objetivo:** rol y tarea exacta.
2. **Reglas:** contexto permitido/información faltante, estilo y reglas de dominio.
3. **Salida:** resumen técnico, componentes, estimación y riesgos/dependencias.
4. **Few-shot:** entrada de ejemplo y salida esperada.
5. **USER:** instrucción, título, descripción del cliente y contexto técnico.

Los subpuntos se almacenan en `prompt_templates.prompt_sections` (JSONB).
SYSTEM, USER y el documento `.prompt.md` se generan desde estos datos. El
modelo se configura únicamente en el agente; los prompts no tienen modelo
preferido. Los nombres de tools no conceden permisos de herramientas. Las variables utilizadas en
USER deben declararse para publicar; el workflow admite tanto `{ticket}` como
`{{ticket_description}}`. Aporta `ticket`, `documentation`, `workspace_context`,
`human_feedback`, `ticket_title` (primera línea de la solicitud),
`ticket_description` (solicitud completa) y `architecture_context` (workspace y
resumen de documentación). Otras variables requieren un consumidor que las
aporte; el workflow actual rechaza las que no conoce.

**Versiones → Abrir para modificar → Guardar borrador** recupera contenido
anterior sin sobrescribir el historial. El borrador pendiente conserva su número
hasta publicarse; la publicación anterior permanece activa. Publicar sustituye
la configuración activa del mismo UUID, conservando referencias y permisos.
Un guardado concurrente desde la web devuelve HTTP 409 para evitar sobrescrituras.

La migración `j74_prompt_sections_versions` adapta los prompts existentes y
crea sus snapshots iniciales, respetando sus números de versión e IDs. Las
filas previamente clonadas siguen siendo recursos separados para no romper
referencias: cada tarjeta conserva su propio historial. Los textos que no se
pueden descomponer se mantienen en campos de contenido anterior. El historial
acompaña al prompt en papelera y restauración; se elimina con él al purgarlo
tras 15 días.

#### Plantilla de skills

La modal de **Skills** sigue `SKILL.md`: nombre en minúsculas con guiones
(máximo 64 caracteres), descripción de activación (máximo 1024), título legible,
licencia, compatibilidad y `allowed-tools`.
Incluye cuatro apartados y dieciséis textos independientes:

1. **Activación:** dos casos de uso y exclusiones.
2. **Recursos:** referencias, assets/plantillas y scripts.
3. **Procedimiento:** inspección; generación de modelo, esquemas y router;
   registro; testing; validación.
4. **Calidad:** tipos/validaciones, protección de campos sensibles y resultado de tests.

Los textos se almacenan en `skill_packages.skill_sections` (JSONB). El backend
genera el frontmatter y el Markdown, sincronizando `template_content` con
`files[entrypoint]`. El editor JSON contiene solo los archivos auxiliares;
no hay dos editores independientes para el archivo principal.
Se conservan los formatos Agent Skill, Copilot instructions y Markdown genérico,
con sus restricciones de nombre del archivo principal y límites del paquete.

Las skills no tienen modelo preferido: se utiliza el modelo del agente.
Las tools son informativas, no conceden permisos, y los scripts no se ejecutan
automáticamente. El frontmatter no incluye un modelo.
Los textos que describen pruebas son instrucciones de la skill, no disparan
tests al guardar.

La migración `k85_skill_template_sections` conserva UUID, asignaciones y archivos
auxiliares. Adapta los documentos existentes a los subpuntos, normaliza nombres
resolviendo colisiones y conserva texto/metadatos no reconocidos y descripciones
largas en campos editables de contenido anterior. No asigna una licencia a
recursos existentes sin información; MIT es el valor inicial para nuevas skills.
Los recursos sin instrucciones quedan en borrador. Las skills también conservan
historial de publicaciones mediante el ciclo común.

La migración `l96_agent_only_models` elimina las preferencias de modelo
de prompts y skills, incluido el campo en los snapshots de prompts y en el
frontmatter generado. Conserva identificadores, versiones, contenido,
asignaciones y permisos. La configuración de modelos de los agentes no cambia.

**Guardar borrador** permite conservar un trabajo incompleto. Los mínimos son:
nombre y tipo para agentes; nombre, identificador y tipo para prompts; nombre
válido, formato y archivo principal compatible para skills; nombre para
proyectos; y nombre, transporte y comando o URL válida para MCP. Los tipos,
formatos y archivo principal tienen valores iniciales cuando corresponde.
Los borradores no se ejecutan. Si un agente tiene un prompt asociado, este
debe estar publicado y activo al publicar el agente. Un prompt publicado
requiere instrucciones de su tipo seleccionado.
Una skill borrador puede tener su archivo principal vacío;
al publicarla debe contener instrucciones. La validación de rutas y límites de
contenido se mantiene incluso en borrador.

#### Ciclo común de publicación

Proyectos (incluidos sus flujos y asignaciones), agentes, prompts, skills y MCP
mantienen una publicación activa y un borrador separado. La primera publicación
es v1. Puedes **Publicar** directamente al crear o editar, o guardar un
borrador sin desactivar la versión activa; guardar sucesivamente no incrementa
otra vez el número del borrador. **Publicar v2** sustituye la publicación activa
y conserva el historial. Los cambios pendientes no afectan a ejecución, lectura
efectiva ni descarga. **Ver publicaciones** muestra u oculta las versiones publicadas.
Los modelos de IA no se incluyen en este ciclo.

Las asignaciones estándar skill-agente también preparan un borrador del agente.
Asignar o retirar una skill no cambia las instrucciones efectivas ni el bundle
hasta publicar el agente; la publicación revalida disponibilidad y permisos.

El RAG utiliza el mismo ciclo para el conjunto de documentos de cada ámbito
global, proyecto o agente. Ingerir y retirar varios documentos prepara un único
borrador; solo publicar sustituye el corpus activo. Las búsquedas y los bundles
siguen usando los fragmentos publicados mientras se prepara la siguiente versión.
Al guardar un flujo se necesita nombre, agente principal y al menos un paso con
nombre y agente asignado. **Guardar y publicar proyecto** publica, previa
confirmación, todos los cambios pendientes del proyecto. Para ingerir un documento
se necesita un ámbito autorizado y un archivo `.md` o `.txt` UTF-8 no vacío de
hasta 2 MiB. **Ingerir y publicar corpus** publica, previa confirmación, todos los
cambios pendientes de ese ámbito. Si la publicación falla, lo guardado permanece
en el borrador.

Eliminar pide confirmación y mueve el recurso a la **Papelera**, sin borrar sus
asignaciones. Durante 15 días un administrador puede restaurarlo. Después se
elimina automáticamente, con una limpieza cada hora mientras el backend está
activo (también al arrancar). Los agentes que referenciaban un prompt purgado
pasan a borrador y necesitan un nuevo prompt. Los nombres y versiones quedan
reservados mientras el recurso está en la papelera. Las ejecuciones históricas
no se eliminan.

### Cliente web móvil (PWA)

El cliente mobile-first está en `mobile-web/`. Ejecuta `npm ci`, copia
`.env.example` a `.env.local` y arranca con `npm run dev`. La URL del backend
debe terminar en `/api/v1`. Las instrucciones de instalación en iOS/Android,
seguridad y limitaciones están en `mobile-web/README.md`.

El despliegue público en Vercel todavía no está configurado.

Capturas con datos sintéticos, en un viewport de 375 × 812:

<img src="docs/mobile-pwa-nueva.png" alt="Nueva incidencia en la PWA" width="220">
<img src="docs/mobile-pwa-aprobacion.png" alt="Aprobación de una ejecución en la PWA" width="220">

### Panel web (fase 3)

El panel Next.js está en `web/`. `docker compose up --build -d` también
lo inicia, sin necesitar Node.js instalado en el equipo. Alternativamente,
con Docker y el backend iniciados, puedes ejecutarlo localmente:

```powershell
cd web
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Abre `http://localhost:3000/login`. El panel permite configurar modelos,
prompts, servidores MCP y agentes, y gestionar conocimiento. Los tickets y
aprobaciones se ejecutan desde la PWA móvil o la extensión de VS Code.
La configuración, las limitaciones de seguridad y
las instrucciones de prueba se explican en `web/README.md`.
Para una guía de uso de la web y de la extensión, consulta el
[manual de usuario](docs/MANUAL_USUARIO.md).

### Extensión de VS Code (fase 4)

La extensión independiente está en `vscode-extension/`. Incluye contexto del
workspace, ejecución SSE, revisión de parches y fallback local con Genkit y
Ollama. Consulta `vscode-extension/README.md` para instalarla y usarla.

### Authentication and LLM gateway

`POST /api/v1/auth/login` accepts JSON with `email` and `password`, or an
OAuth2 form with `username` (the email) and `password`. Use the returned bearer
token with `GET /api/v1/auth/me`. `/` and `/api/v1/health` are public; the
configuration endpoints require a token. Configure a private
`JWT_SECRET_KEY` and the desired token lifetime in `.env`. The example secret
and demo account are insecure, and this development setup has no login rate
limiting; do not expose it or use it in production.

The web login requests a `configuration` scope in its JSON login. Tokens with
that scope cannot access executions or test models; the web proxy
also excludes execution and model-test routes. Logins without a scope retain
the `execution` scope for existing mobile and VS Code clients. This scope is
not proof of the client: anyone with valid credentials can request an execution
token directly. In legacy mode, previously issued tokens without a scope remain
valid with execution access until expiry. The identity cutover invalidates them.

The LiteLLM gateway uses the model's identifier and configured token and
temperature limits; Ollama also uses `OLLAMA_API_BASE`. Configure provider API
keys in `.env`. Groq, Gemini, OpenRouter and Ollama identifiers must use their
LiteLLM provider prefix so credentials cannot be sent to a different provider.
It returns content, token usage, `cost` and `cost_usd`; if pricing is
unavailable, zero is used only for Ollama or models with a `:free` suffix.
Other missing prices raise an error instead of silently reporting zero.

The authenticated configuration API provides list, create, read, partial
update (`PATCH` or `PUT`), and delete operations for `/api/v1/models`,
`/api/v1/prompts`, `/api/v1/mcp-servers`, and `/api/v1/agents`. Prompt cloning
is available at `POST /api/v1/prompts/{id}/clone`, and
`POST /api/v1/models/{id}/test` calls the configured provider and can consume
quota. MCP environment values are stored as plaintext in PostgreSQL but all
are masked as `********` in API responses, as are values in `headers_json`.
An update containing that marker preserves an existing value; omit a key from
the corresponding dictionary to remove it. Use HTTP headers for remote
authentication, not credentials embedded in URLs.
Do not store production secrets in this development setup.

### Proyectos y asignaciones por proyecto

La sección **Proyectos** está disponible solo para administradores y gestores,
con controles equivalentes en la navegación, la página y la API. Los gestores
gestionan sus propios proyectos; los administradores pueden gestionar todos.
El propietario se establece desde la sesión autenticada, no desde el formulario.
Los gestores solo pueden asignar recursos a los que ya tienen acceso.

Cada proyecto tiene nombre, descripción y listas independientes de agentes,
prompts, skills, servidores MCP con tools seleccionadas y modelos IA.
El registro de la API almacena y devuelve `agents`, `prompt_ids`, `skill_ids`,
`allowed_mcp_ids` y `model_ids` como listas; todas permiten selección múltiple.
En Proyectos se añaden recursos mediante combos y se muestran los seleccionados
con un botón **Quitar**. Las herramientas MCP mantienen su selección explícita.
Solo se pueden asignar agentes publicados: selecciona un modelo en **Agentes**,
guarda el borrador y pulsa **Publicar vN**; los agentes sin primera publicación no aparecen.
Los modelos se eligen del catálogo almacenado, deben estar disponibles y
autorizados para el usuario. La lista del proyecto no cambia el modelo preferido
de los agentes ni ejecuta o refresca proveedores.
Cada agente del proyecto puede tener un prompt
específico y skills y MCP/tools adicionales aunque el agente estándar no los tenga.
Un prompt específico debe pertenecer al proyecto; sin override se hereda el
prompt estándar. Las skills y MCP adicionales también deben pertenecer al
proyecto, y las tools adicionales deben ser un subconjunto de las habilitadas
para ese proyecto. Seleccionar un MCP para el proyecto no lo concede a todos
los agentes ni habilita automáticamente sus tools.

La configuración efectiva une las skills y MCP/tools estándar con las
asignaciones adicionales del proyecto. Las skills no conceden permisos:
se valida que sus requisitos MCP estén cubiertos por esa configuración efectiva,
que los recursos estén publicados/activos y que el usuario esté autorizado.
Nada modifica el agente estándar, sus versiones, las asignaciones globales de
skills ni las credenciales del servidor MCP. Quitar una asignación del formulario
retira también sus referencias específicas dentro de ese proyecto.

- `GET /api/v1/projects`: listado visible.
- `POST /api/v1/projects`: crear.
- `GET /api/v1/projects/{id}`: leer.
- `PUT /api/v1/projects/{id}`: reemplazar nombre, descripción y asignaciones
  completas en una transacción; no es un PATCH parcial.
- `DELETE /api/v1/projects/{id}`: eliminar solo el proyecto y sus asignaciones,
  con confirmación en la web; no elimina los recursos estándar.
- `GET /api/v1/projects/{id}/agents/{agent_id}/effective`: consultar y validar
  las capacidades efectivas sin ejecutar IA ni conectar con MCP.

La migración `q41_project_assignments` crea tablas separadas con claves foráneas
y restricciones de pertenencia. La identidad sigue en su base de datos independiente;
`owner_id` es el UUID de identidad, sin una FK a los usuarios legacy. Los recursos
en papelera se conservan durante los 15 días existentes; al purgarlos se retiran
sus referencias en proyectos. Un MCP referenciado por un proyecto no puede
eliminarse definitivamente hasta retirar sus asignaciones. La migración
`r52_project_models` añade las relaciones de modelos IA con claves foráneas y
sin duplicados. Los proyectos existentes empiezan con una lista vacía de modelos;
sus demás asignaciones se conservan. Un modelo referenciado por un proyecto no
puede eliminarse definitivamente hasta retirarlo de su lista.

Esta sección gestiona configuración: los clientes de ejecución existentes
siguen usando su workflow estándar; no seleccionan automáticamente un proyecto.

### Official MCP catalog and local/remote deployment

The official registry documentation is at
<https://registry.modelcontextprotocol.io/docs>. Its paginated
`GET /v0.1/servers?version=latest&limit=100` API supplies descriptions,
versioned application packages and remote endpoints, **not tool inventories**.
The backend follows every cursor, persists complete per-server metadata and
keeps pagination statistics in the catalog snapshot. It processes one page at
a time in a single transaction, without retaining the entire download in RAM.
Only the administrator's **Refrescar catálogo MCP**
operation downloads that catalog; opening agents or skills reads PostgreSQL.

The panel uses exclusive local/remote groups, name search and server-side pagination.
Name search is also available for configured MCP servers, filtering the complete
authorized list already loaded without connecting to any MCP.
Only the selected group's refresh button is enabled. A server with both packages
and remote endpoints appears in both groups. Entries without any published
connection have a read-only **Sin conexión publicada** group rather than an
invented installation or URL. Configured servers remain separate from catalog
entries: importing or refreshing never installs a package,
starts a command, connects to an MCP endpoint, modifies credentials or activates
a server. Removed catalog entries are retained as unavailable.

- **Local:** a published application/package needs installation in its execution
  environment. For stdio this is the backend container, not the user's PC.
  Install and pin the reviewed application in your Docker image or mount it
  deliberately; enter its executable and arguments manually. An installed
  application exposing HTTP can also be classified as local, using a reachable
  URL such as `host.docker.internal` for a host application.
- **Remote:** connect to a provider-hosted SSE or Streamable HTTP URL without
  installing the server locally. This may still require credentials, network
  access or a provider subscription. Configure HTTP headers explicitly; an
  automatic OAuth onboarding flow is not implemented.

After configuration, activate and explicitly discover the server's tools.
Discovery persists names, descriptions and input schemas in
`discovered_tools_json`. Agents and skills choose configured MCP UUIDs and
individual tools in `allowed_mcp_ids` and `mcp_tools_json`. An empty selection
grants no tools, and newly discovered tools do not expand existing selections.
Agent version snapshots include these selections.

Skill MCP selections are requirements, not additional permissions: the agent
using a skill must already allow its MCPs/tools, and identity grants are checked
again at execution. The current workflow invokes MCP tools in its Knowledge
phase; selections for other roles are persisted without changing that workflow.
The migration `p30_mcp_registry_bindings` preserves existing server UUIDs and
credentials and adapts legacy agent selections and version snapshots.

### MCP discovery

`POST /api/v1/mcp-servers/{id}/discover` connects to an active stdio, SSE or Streamable HTTP
server, returns its tools with descriptions and input schemas, and **replaces
the server's enabled tool list with every discovered tool**. Review and restrict
that list afterwards through the MCP server update endpoint. The backend MCP
manager executes only tools in that list, with a 30-second operation timeout;
the knowledge agent also enforces its per-server selected tools, identity grants
and approval setting, rechecking selections before executing each call.

The example filesystem server downloads its npm package on first use and
accesses `/workspace` inside the container, which is empty and is not mounted
to the host by default. Mount only a deliberately selected workspace if needed.
Configured environment variables are passed to stdio processes; remote
authentication uses `headers_json`. Tool output and descriptions come from the
server and are untrusted.

**Security:** discovering a stdio server starts its configured command with the
backend's privileges, and a remote URL can reach backend-accessible networks.
Creation/deletion and registry refresh require administrator access; changes
and discovery require permission to modify the configured MCP resource.
Unrestricted commands and plaintext MCP credentials require additional hardening
before exposing this setup to untrusted users.

### Knowledge base (RAG)

The authenticated `POST /api/v1/knowledge/ingest` accepts JSON
`{"source_name": "architecture.md", "content": "..."}` or multipart form
data with a UTF-8 `file` ending in `.md` or `.txt` (maximum 2 MiB).
Text is split into 800-character chunks with 100-character overlap. Repeated
uploads append chunks; `DELETE /api/v1/knowledge/{source_name}` removes all
chunks for that source **within the specified scope**. Search with `GET /api/v1/knowledge/search?q=...&top_k=5`;
results include the cosine similarity `score` (higher is more similar).
In identity mode, add `project_id=<UUID>` to ingest, search, source listing,
reindex and deletion requests. Administrators can access all projects; managers
can access only their own. Developers cannot manage or query project knowledge.
Without a project, only administrators can access the retained global corpus.
An optional `agent_id=<UUID>` must identify a published, authorized agent assigned
to that project. Uploads bind the document to that agent; agent searches include
its documents and project-wide documents, never other agents' private documents,
other projects or the global corpus. Deletion/reindex use the exact document
scope, so identical filenames in another project or agent are not affected.

FastEmbed loads `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
(384 dimensions, including Spanish) on the first ingestion or search.
The first request requires network access to download the model and can take
longer; embeddings subsequently run locally on CPU without an embedding API key.
If the model cannot be loaded, the API reports an error instead of storing
incomplete chunks. Mount a persistent FastEmbed cache if model downloads should
survive container recreation.

Migration `s63_project_knowledge` preserves existing content and vectors as
global legacy documents, labelled with their original embedding model. Searches
exclude incompatible vectors. `GET /api/v1/knowledge/sources` lists document
scopes, chunk counts and pending reindex counts; `POST /api/v1/knowledge/reindex`
with `source_name` and scope query parameters regenerates pending vectors in
batches, committing only when all batches succeed. Administrators can move a
global document with `POST /api/v1/knowledge/assign` and JSON
`{"source_name":"old.md","project_id":"<UUID>","agent_id":null}`.
Existing project assignments are not modified. The Knowledge web panel provides
project/agent selectors, source management, legacy-document assignment and
explicit multilingual reindexing.
Downgrade refuses to discard project scopes while scoped documents remain.
For global documents it preserves original-model vectors and clears only
incompatible vectors before returning to the legacy schema.

### Multi-agent workflow

The authenticated `POST /api/v1/executions/stream` accepts
`{"ticket_text": "...", "workflow_type": "auto", "workspace_context": {}}`
and streams SSE. `workflow_type` can also be `incidencia`, `requerimiento`,
or `consulta`; these force the selected route while retaining the router's
original classification in the execution trace. Optional `model_id` selects
one model for the entire execution, and `mcp_server_ids` restricts Knowledge
to an active subset of its currently authorized MCP servers. An empty list
disables MCP; an omitted or null list uses the agent configuration. These
overrides persist through approval pauses without changing shared settings.
In identity mode, optional `project_id` selects the RAG corpus for the execution.
The configured Knowledge agent must belong to that project and remain authorized.
The scope is recorded in the execution policy and revalidated during retrieval,
event replay and approval/resume; no global-corpus fallback is permitted for a
project execution. This does not change standard agents' models, prompts or
project MCP/skill overrides. Clients omitting `project_id` retain their existing
execution behavior.
The first
`execution_started` event contains the execution ID; subsequent events include
`node_started`, `tool_called`, `node_completed`, `approval_required`,
`workflow_completed` or `error`. Each event has a JSON `data` field and an
SSE event name. Node outputs and the architect proposal are included in the
relevant events; final outputs and accumulated token/cost totals appear on
completion.

The stream closes at an approval pause. Submit
`POST /api/v1/executions/{id}/approve` with
`{"approved": true, "feedback": null}` or a rejection with feedback; the
response is another SSE stream, ending at the next pause or completion.
Use `GET /api/v1/executions` (`limit` and `offset` supported) and
`GET /api/v1/executions/{id}` for the owner's history and audit trace. Another
user cannot read or approve an execution. Disconnecting an SSE client does not
cancel the worker. Reconnect with `GET /api/v1/executions/{id}/events?after=N`
using the last received event's numeric `cursor`; only the owner can observe
the stream. Do not retry creation or approval POSTs automatically.

Workers run in the backend process, not in a durable job queue. A graceful
shutdown cancels running work and marks it failed; an abrupt process failure
may leave it `running`, and it is not automatically restarted. Persisted
approval pauses survive restarts. A provider call already sent or an MCP side
effect already performed cannot be undone by cancellation.

For example, after obtaining a bearer token in `$token` (PowerShell):

```powershell
curl.exe -N -X POST http://127.0.0.1:8000/api/v1/executions/stream `
  -H "Authorization: Bearer $token" -H "Content-Type: application/json" `
  --data '{"ticket_text":"Explain the architecture","workflow_type":"auto","workspace_context":{}}'
```

Real requests use the configured LLM provider and may consume quota.

### Optional Langfuse observability

Langfuse is disabled by default. To enable it, set `LANGFUSE_PUBLIC_KEY` and
`LANGFUSE_SECRET_KEY` in your existing `.env`, and optionally set
`LANGFUSE_HOST` to your HTTPS Langfuse installation (the default is
`https://cloud.langfuse.com`). Restart the backend after configuring it. Both
keys are required; incomplete configuration stops startup with an explicit
error. Never commit your credentials.

The backend exports only the fixed agent role and provider category, duration,
token counts, cost, a generic failure status, and a deterministic trace ID
derived from the execution UUID. Observations from the same execution share
that trace ID, including across approvals. Prompts, responses, model identifiers,
MCP tools and arguments, provider URLs, provider credentials and exception
messages are not sent. Langfuse itself requires its credentials for
authentication. Tracing uses an isolated OpenTelemetry provider rather than
the automatic LiteLLM callback, so unrelated spans are not exported. A failed
observation is logged without its contents and does not block the LLM call.
Telemetry is flushed on backend shutdown; abrupt termination or exporter/network
failures can lose buffered observations.

Each role must have exactly one configured agent, an existing model and an
active prompt. Configuration is read again for each node. A `CONSULTA`
finishes after knowledge; other ticket types run architect and developer.
Router `next_agents` is included in the decision but does not override this
fixed routing. If `requires_approval` is set, router and knowledge pause before
execution, architect pauses after its proposal, and developer pauses before
execution. Rejecting architect or developer returns to architect with feedback;
rejecting router or knowledge fails the execution. The default seed therefore
requires separate architect and developer approvals.

Knowledge searches RAG and may invoke only MCP servers assigned to its agent
and tools enabled on those servers. These tools run with backend privileges and
may have side effects. Enable only trusted tools; agent configuration is not an
isolation boundary. LLM results must match the structured output schemas.
The execution record includes ticket context and generated content: treat the
database as sensitive.

Run the backend tests against the running Docker services with
`docker compose exec backend pytest -v`. Database tests use isolated,
transactionally rolled-back schemas.

Stop the containers with `docker compose down`; data remains in the
`pgdata` volume. A previous `postgres_data` volume is not automatically
migrated to `pgdata`. The initialization script runs only when creating an
empty volume. If reusing an existing volume without the extension, create it in
the configured database with `CREATE EXTENSION IF NOT EXISTS vector;`. Changing
PostgreSQL settings does not modify existing credentials or databases.

## Features

The following section describes the legacy extension. The current AI Delivery
application is in `backend/`, `web/`, and `vscode-extension/`; its architectural
refactoring is still in progress.

- 🏗️ **Clean Architecture** - Presentation, Application, Domain, Infrastructure, and Shared layers
- 🔌 **AI Provider Abstraction** - Ready for Genkit and multiple AI providers
- 🎨 **Sidebar & WebView** - Built-in UI components
- 📦 **VSIX Ready** - Pre-configured for VS Code Marketplace
- 🧪 **Test Framework** - Unit and integration tests with @vscode/test-electron
- 🔧 **TypeScript** - Full type safety with strict mode
- 🎯 **CI/CD Ready** - GitHub Actions workflows included
- 📱 **Cross-platform** - Windows, macOS, and Linux support

## Project Structure

```
legacy-extension/src/
├── extension.ts              # Extension entry point
├── presentation/             # UI Layer
│   ├── sidebar/             # Sidebar webview
│   ├── webview/             # Main webview panel
│   └── commands/            # Command registry
├── application/             # Business Logic Layer
│   ├── services/            # Application services
│   └── dto/                 # Data transfer objects
├── domain/                  # Domain Layer
│   ├── entities/            # Domain entities
│   ├── repositories/        # Repository interfaces
│   └── valueobjects/        # Value objects
├── infrastructure/          # Infrastructure Layer
│   ├── ai/                  # AI providers
│   ├── config/              # Configuration
│   └── logger/              # Logging
├── shared/                  # Shared Utilities
│   ├── types/               # Type definitions
│   ├── constants/           # Constants
│   └── utils/               # Utilities
└── tests/                   # Test Suite
    ├── unit/                # Unit tests
    ├── integration/         # Integration tests
    └── fixtures/            # Test fixtures
```

## Getting Started

### Prerequisites

- Node.js 18+
- npm 9+
- VS Code 1.85+

### Installation

```bash
# Clone and navigate
git clone <repository>
cd ai-vscode-extension

# Install dependencies
npm install

# Build for development
npm run esbuild:dev

# Start development with file watching
npm run esbuild:watch
```

### Development

Press `F5` in VS Code to launch the extension in debug mode.

**Available Commands:**

- `AI Extension: Hello World` - Test command
- `AI Extension: Open Sidebar` - Open the sidebar
- `AI Extension: Open WebView` - Open the webview panel

### Scripts

```bash
# Build
npm run compile              # Compile TypeScript
npm run esbuild:dev         # Development build with sourcemaps
npm run esbuild:prod        # Production build (minified)
npm run esbuild:watch       # Watch mode during development

# Quality
npm run lint                # Run ESLint
npm run lint:fix            # Fix ESLint issues
npm run format              # Format code with Prettier
npm run format:check        # Check formatting

# Testing
npm run test                # Run all tests
npm run test:unit           # Run unit tests
npm run test:integration    # Run integration tests

# Packaging
npm run package             # Create VSIX package
npm run package:dev         # Create dev VSIX (pre-release)
npm run publish             # Publish to VS Code Marketplace

# Maintenance
npm run clean               # Remove build artifacts
```

## Architecture Overview

Dependency boundaries cover the backend, administration web, mobile PWA and both
extensions. Domain/application own rules and typed contracts; HTTP, database,
LLM/MCP, editor and storage adapters are supplied by composition roots. See
[Architecture Guide](docs/ARCHITECTURE.md) for the monorepo boundaries.

The required CI quality gate checks dependency direction using ASTs:

```sh
python scripts/check_architecture.py --self-test
node scripts/check-architecture.mjs --self-test
```

The layer examples below describe the legacy extension.

### Clean Architecture Layers

#### 1. **Presentation Layer** (`legacy-extension/src/presentation/`)
- Handles all UI interactions (sidebar, webview, commands)
- No business logic
- Delegates to Application layer

#### 2. **Application Layer** (`legacy-extension/src/application/`)
- Orchestrates business processes
- Contains use cases and services
- Coordinates between Presentation and Domain layers

#### 3. **Domain Layer** (`legacy-extension/src/domain/`)
- Pure business logic
- Entities, value objects, and repository interfaces
- No external dependencies

#### 4. **Infrastructure Layer** (`legacy-extension/src/infrastructure/`)
- External service integrations (AI providers, logging, config)
- Implements domain repository interfaces
- Handles external communication

#### 5. **Shared Layer** (`legacy-extension/src/shared/`)
- Cross-cutting utilities, types, and constants
- Framework-free type definitions; logging implementations live in infrastructure
- No business logic

## AI Provider Integration

The extension uses an abstraction for AI providers, making it easy to add new ones.

### Current Providers

- **Mock Provider** - For development and testing (default)

### Adding a New Provider

1. Create a new provider in `legacy-extension/src/infrastructure/ai/`:

```typescript
export class NewAIProvider extends BaseAIProvider {
  name = 'New Provider';

  async isConfigured(): Promise<boolean> {
    // Check if configured
  }

  async testConnection(): Promise<boolean> {
    // Test connection
  }

  async generateCompletion(prompt: string): Promise<string> {
    // Implementation
  }

  async *streamCompletion(prompt: string): AsyncIterableIterator<string> {
    // Implementation
  }
}
```

2. Register in `AIProviderFactory`:

```typescript
case AI_PROVIDERS.NEW:
  return new NewAIProvider();
```

3. Initialize in the sidebar or webview when needed.

## Testing

The project includes a test framework with support for unit and integration tests.

### Running Tests

```bash
npm test                    # All tests
npm run test:unit          # Unit tests only
npm run test:integration   # Integration tests only
```

### Test Structure

- Unit tests: `legacy-extension/src/tests/unit/`
- Integration tests: `legacy-extension/src/tests/integration/`
- Test fixtures: `legacy-extension/src/tests/fixtures/`

## CI/CD Pipeline

Three GitHub Actions workflows are configured:

1. **Build & Test** (`build.yml`)
   - Runs on push and PRs
   - Tests on Windows, macOS, and Linux
   - Packages the extension

2. **Code Quality** (`quality.yml`)
   - ESLint validation
   - Prettier format checking
   - TypeScript compilation

3. **Release & Publish** (`release.yml`)
   - Triggered on version tags
   - Creates GitHub release
   - Publishes to VS Code Marketplace

## Configuration

### Extension Settings

Add to `package.json` `contributes.configuration`:

```json
"configuration": {
  "properties": {
    "ai-extension.aiProvider": {
      "type": "string",
      "default": "mock",
      "description": "AI Provider to use"
    }
  }
}
```

## Publishing to VS Code Marketplace

1. Update version in `package.json`
2. Create a release tag: `git tag v0.1.0`
3. Push tags: `git push --tags`
4. GitHub Actions will automatically:
   - Run tests
   - Build extension
   - Create release
   - Publish to marketplace (requires `VSCE_TOKEN`)

### Prerequisites for Publishing

1. VS Code Marketplace account
2. Publisher name in `package.json`
3. Personal Access Token (PAT) stored as `VSCE_TOKEN` secret

## Development Tools

### TypeScript Path Aliases

The project is configured with path aliases for cleaner imports:

```typescript
// Instead of:
import { SidebarProvider } from '../../../presentation/sidebar/sidebarProvider';

// Use:
import { SidebarProvider } from '@presentation/sidebar/sidebarProvider';
```

Available aliases:
- `@presentation/*` → `legacy-extension/src/presentation/*`
- `@application/*` → `legacy-extension/src/application/*`
- `@domain/*` → `legacy-extension/src/domain/*`
- `@infrastructure/*` → `legacy-extension/src/infrastructure/*`
- `@shared/*` → `legacy-extension/src/shared/*`

## Debugging

### VSCode Debugging

1. Open the extension in debug mode (F5)
2. Set breakpoints in TypeScript files
3. Debug console opens automatically

### Logging

Use the centralized logger:

```typescript
import { ExtensionLogger } from '@shared/utils/logger';

const logger = ExtensionLogger.getInstance();
logger.info('Message');
logger.error('Error', error);
```

## Best Practices

1. **Type Safety**: Always use TypeScript types, no `any`
2. **Error Handling**: Use try-catch and log errors
3. **Separation of Concerns**: Keep layers independent
4. **Testing**: Write tests for new features
5. **Documentation**: Add JSDoc comments to public APIs

## Dependencies

### Core
- `@types/vscode` - VS Code API types
- `vscode-nls` - Internationalization support
- `vscode-uri` - URI utilities

### UI
- `@vscode/webview-ui-toolkit` - VSCode UI components

### Development
- `typescript` - Language
- `esbuild` - Bundler
- `eslint` - Linter
- `prettier` - Formatter
- `@vscode/test-electron` - Test runner

## Future Enhancements

- [ ] Genkit AI integration
- [ ] Multiple AI provider support (OpenAI, Anthropic, Gemini)
- [ ] Persistent configuration
- [ ] Message history storage
- [ ] Prompt templates
- [ ] Code analysis features
- [ ] Custom theme support
- [ ] Internationalization (i18n)

## License

MIT

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linting
5. Submit a pull request

## Support

For issues and feature requests, please open an issue on GitHub.
