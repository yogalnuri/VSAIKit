# AI Delivery Control Plane para VS Code

Extensión independiente que muestra el login en la barra lateral y, tras iniciar
sesión, un panel central para descargar, instalar y usar proyectos y agentes.
Requiere VS Code 1.95 o superior y Node.js 20 para desarrollarla.

## Desarrollo e instalación

```powershell
cd vscode-extension
npm ci
npm run compile
npm test
npm run package
code --install-extension .\argos.vsix
```

Para depurar, abre `vscode-extension` como carpeta en VS Code y pulsa F5.
La ventana de desarrollo abrirá el repositorio padre. La extensión aparece en
la barra de actividad como **AI Delivery**.

## Uso

1. La barra lateral muestra solo el login. Puedes entrar con usuario y contraseña
   o con SSO. El JWT se guarda en `SecretStorage`, separado por origen del
   backend. Cerrar sesión elimina la copia local, pero no revoca el JWT en el
   servidor.
2. Al iniciar sesión, la barra lateral se cierra y el panel central lista los
   proyectos a los que tienes acceso.
3. **Descargar** guarda el proyecto en `.argos/` del workspace. Solo puede haber
   un proyecto activo a la vez.
4. Indica la carpeta relativa del proyecto para respuestas Markdown y pulsa
   **Instalar proyecto**. Se instalan y habilitan automáticamente los agentes,
   prompts, skills y demás recursos descargados.
5. Si el proyecto publica **pasos de instalación** (proveedores, servidores MCP
   y skills), aparecen en el chat con un botón **Aprobar** por paso. Cada paso
   es una decisión del usuario y puede aprobarse más tarde. Si el paso tiene un
   comando (`command`), al aprobarlo se muestra y, tras confirmar, se ejecuta
   en una terminal de VS Code. El chat permanece
   bloqueado hasta aprobar todos los pasos. La aprobación se guarda en
   `.argos/`, así que una instalación incompleta se reanuda al reabrir el
   workspace. La extensión registra la aprobación; la configuración local de
   MCP y la copia de skills todavía no se ejecutan automáticamente.
6. Se muestra solo el chat. Selecciona en él el agente con el que quieres hablar.
   El chat utiliza su configuración descargada y su modelo local Ollama.

Para cambiar de proyecto, ejecuta **AI Delivery: Eliminar proyecto local** en
la paleta de comandos y confirma la eliminación. Las respuestas Markdown no se
eliminan. Para cambiar el destino de respuestas utiliza **AI Delivery: Cambiar
carpeta de respuestas** en la paleta de comandos. Las definiciones de flujos se descargan, pero su ejecución y
reanudación todavía no están disponibles.

La extensión es solo un cliente: no administra usuarios ni proyectos, solo
descarga e instala lo que el backend publica.

La descarga incluye la configuración autorizada del proyecto, agentes y sus
instrucciones, prompts, skills, modelos, flujos y fragmentos de conocimiento
del proyecto y sus agentes autorizados. Se guarda en `.argos/bundle.json`:
trátalo como información sensible y evita incluirlo en control de versiones.
Revocar el acceso no borra automáticamente una copia ya descargada; elimínala
del equipo cuando deje de ser necesaria. Para actualizar la copia, elimina el
proyecto local y vuelve a descargarlo: esto borra también las modificaciones
locales de prompts. Las instalaciones anteriores con el bundle completo siguen
funcionando.

El chat busca coincidencias de palabras en el conocimiento descargado, sin
búsqueda semántica, y respeta el ámbito de cada agente. No se descargan pesos
de modelos, credenciales ni comandos, URL o secretos de MCP. La configuración y
ejecución local de MCP aún no están implementadas.

## Chat local

El chat requiere Ollama en el equipo de la extensión con el modelo asignado
al agente ya instalado, por ejemplo `ollama pull qwen2.5-coder:7b`.
Usa las instrucciones y skills descargadas con `genkitx-ollama`. Solo se admite
el proveedor Ollama; otros proveedores muestran un error, sin cambiar de modelo.

Configuración `argosAgents`:

- `backendUrl`: origen FastAPI; HTTP solo en localhost, HTTPS en otros hosts.
- `localOllamaModel`: modelo de respaldo solo para instalaciones antiguas.
- `ollamaUrl`: origen HTTP local, por defecto `http://127.0.0.1:11434`.
