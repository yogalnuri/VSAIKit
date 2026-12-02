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

La configuración incluida es **solo para desarrollo**. La cuenta demo y las
credenciales de base de datos son públicas, y los puertos del backend y de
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

- Backend: <http://127.0.0.1:8000>
- Estado de la API: <http://127.0.0.1:8000/api/v1/health>
- Documentación de la API: <http://127.0.0.1:8000/docs>

Al arrancar se aplican las migraciones y, si aún no existe el usuario demo, se
crean las configuraciones iniciales. Si el usuario demo ya existe, el seed no
restaura automáticamente configuraciones que se hayan modificado o eliminado.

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

Las llamadas a proveedores externos, incluido **Probar conexión**, pueden
consumir cuota o generar costes. Revisa las condiciones de tu proveedor.

## 2. Usar la web

### 2.1. Iniciar la aplicación y acceder

Con el backend iniciado, abre otra terminal en la raíz del proyecto:

```powershell
cd web
npm ci
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

Abre <http://localhost:3000/login>. El botón demo rellena los datos de acceso;
después pulsa **Entrar**:

| Campo | Valor de desarrollo |
| --- | --- |
| Email | `demo@tfm-ai.dev` |
| Contraseña | `DemoTFM2026!` |

Si el backend está en otro origen, configura `NEXT_PUBLIC_API_URL` en
`web/.env.local` con ese origen, sin `/api/v1`, y reinicia Next.js. Fuera de
localhost se exige HTTPS. La web guarda el JWT en una cookie `HttpOnly`; al
cerrar sesión elimina la cookie, pero el token sigue siendo válido en el backend
hasta que caduque.

### 2.2. Configurar modelos

En **Modelos IA** puedes consultar, añadir, editar y eliminar configuraciones.

1. Pulsa **Añadir modelo** o **Editar**.
2. Indica nombre, proveedor, identificador, temperatura y máximo de tokens.
   El identificador debe corresponder al proveedor, por ejemplo
   `groq/llama-3.3-70b-versatile`.
3. Pulsa **Guardar modelo**. Usa **Probar conexión** si deseas enviar una
   petición real de prueba al proveedor.
4. En **Agentes**, asigna el modelo a los agentes que deban utilizarlo.
   Marcarlo como predeterminado no cambia por sí solo sus asignaciones.

Eliminar un modelo que aún está referenciado por un agente puede ser rechazado.

### 2.3. Editar y versionar prompts

En **Prompts**, selecciona una plantilla y una versión. Puedes editar el prompt
de sistema, la plantilla de usuario, el esquema JSON opcional y el estado
activo. Pulsa **Guardar plantilla** para conservar los cambios.

Para crear una nueva versión a partir de la versión **guardada**, pulsa
**Clonar nueva versión**, edítala y guárdala. Para que un agente utilice esa
versión, selecciónala como **Prompt activo** en su tarjeta de **Agentes** y
guarda el agente. También puedes crear una plantilla nueva o eliminar una
versión; una versión utilizada por un agente puede estar protegida frente al
borrado.

### 2.4. Configurar servidores MCP

En **Servidores MCP**, usa **Añadir servidor** o **Editar** para configurar:

- Nombre y transporte `stdio` o `sse`.
- Comando o URL, argumentos en formato JSON y herramientas habilitadas.
- Variables de entorno y estado activo.

Los valores existentes se muestran enmascarados, pero el backend los almacena
en texto plano y son compartidos por usuarios autenticados. No guardes ahí
secretos de producción.

**Descubrir herramientas** se conecta al servidor y, para `stdio`, ejecuta su
comando en el backend. Además, **reemplaza** la lista de herramientas
habilitadas con las descubiertas. Acepta solo servidores de confianza y revisa
después la lista. Para que un agente pueda usarlas, asigna el servidor en
**Agentes**.

El servidor de ejemplo usa `/workspace` dentro del contenedor: no es tu
carpeta local y está vacío salvo que configures un montaje deliberadamente. Su
primera ejecución puede descargar el paquete npm correspondiente.

### 2.5. Configurar agentes

En **Agentes**, cada tarjeta permite seleccionar el modelo, un prompt activo,
los servidores MCP permitidos y si **Requiere aprobación humana**. Guarda la
tarjeta después de hacer cambios. La configuración es compartida y se consulta
cuando el flujo carga cada agente; no es una selección privada por ejecución.

Por defecto, el arquitecto y el developer requieren aprobaciones separadas. Si
eliminas un agente, los flujos que necesiten su rol pueden fallar.

### 2.6. Documentación y búsqueda

En **Knowledge (RAG)**:

1. En **Subir documentación**, elige un archivo `.md` o `.txt` UTF-8 de hasta
   2 MiB y pulsa **Ingerir documento**.
2. En **Búsqueda semántica**, escribe una consulta y pulsa **Buscar**.
3. Revisa los fragmentos y su similitud. **Eliminar documento** elimina todos
   los fragmentos con ese nombre de origen.

Volver a subir un archivo añade fragmentos: no sustituye los anteriores. La
base de conocimiento se comparte entre usuarios autenticados. La primera
ingestión o búsqueda descarga el modelo de embeddings FastEmbed y puede tardar
más; necesita acceso a la red durante esa descarga.

### 2.7. Ejecutar un ticket en Playground

1. Abre **Playground**, describe el ticket o incidencia y pulsa **Iniciar
   ejecución**. No incluyas secretos ni datos que no deban enviarse al proveedor.
2. Sigue el **Timeline**. Según el tipo de ticket, el flujo puede terminar tras
   el paso de conocimiento o continuar con arquitectura y desarrollo.
3. Cuando aparezca **Aprobación requerida**, revisa la propuesta, añade feedback
   si lo deseas y pulsa **Aprobar** o **Rechazar**. El rechazo puede provocar
   una nueva propuesta o detener la ejecución según el agente.
4. Revisa el diseño, la estimación y el código propuesto. Los diffs de la web
   son de **solo lectura**: no modifican archivos del equipo. Los diagramas
   Mermaid compatibles se renderizan; en caso contrario se conserva su fuente.
5. Si se interrumpe la conexión, usa el ID de ejecución en **Consultar
   ejecución por ID** y pulsa **Consultar estado** antes de volver a actuar.

### 2.8. Historial y métricas

En **Historial / Métricas** consulta ejecuciones, tokens, coste acumulado y
latencia media por modelo. Pulsa **Ver** para revisar el detalle. Las medias
solo incluyen llamadas con métricas de latencia registradas; las ejecuciones
antiguas sin esos datos no se incluyen.

## 3. Usar la extensión de VS Code

### 3.1. Instalar y abrir

Si ya dispones del archivo `vscode-extension/ai-delivery-control-plane-0.1.0.vsix`,
puedes instalarlo desde la terminal:

```powershell
code --install-extension .\vscode-extension\ai-delivery-control-plane-0.1.0.vsix
```

Si el VSIX no existe, genéralo desde la raíz:

```powershell
cd vscode-extension
npm ci
npm run package
code --install-extension .\ai-delivery-control-plane-0.1.0.vsix
```

Reinicia o recarga VS Code si es necesario. Abre una carpeta local de confianza
y selecciona **AI Delivery** en la barra de actividad. También puedes usar la
paleta de comandos con **AI Delivery: Analizar selección** o **AI Delivery:
Resolver incidencia**. El primer comando prepara un ticket; debes iniciar
la ejecución desde la vista.

### 3.2. Conectar e iniciar sesión

1. Asegúrate de que el backend está iniciado.
2. En la vista **AI Delivery**, pulsa **Configuración** y comprueba
   `tfmAgents.backendUrl`, por defecto `http://127.0.0.1:8000`.
3. Pulsa **Iniciar sesión** e introduce el email y la contraseña demo indicados
   en la sección 2.1, o tus credenciales configuradas.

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
| `tfmAgents.localOllamaModel` | `qwen2.5-coder:7b` |
| `tfmAgents.ollamaUrl` | `http://127.0.0.1:11434` |
| `tfmAgents.offline` | `false` |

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
| La ejecución se interrumpe | En la web, consulta el estado por ID antes de reintentar. En la extensión, comprueba el historial en la web para evitar duplicar una ejecución ya iniciada. |
| No puedo aplicar un parche | Reabre el diff; comprueba que la ruta está en el workspace, que el archivo no ha cambiado y que el bloque de búsqueda aparece una sola vez. |
| La extensión no aparece | Comprueba la instalación del VSIX, recarga VS Code y busca **AI Delivery** en la barra de actividad o en la paleta de comandos. |

Para detener los contenedores sin borrar el volumen de datos:

```powershell
docker compose down
```

Ejecuta este último comando desde la raíz del proyecto. Si quieres conservar la
base de datos, no añadas `--volumes`.
