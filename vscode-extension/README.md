# AI Delivery Control Plane para VS Code

Extensión independiente para ejecutar el flujo del backend y revisar propuestas
en el editor. Requiere VS Code 1.95 o superior y Node.js 20 para desarrollarla.

## Desarrollo e instalación

```powershell
cd vscode-extension
npm ci
npm run compile
npm test
npm run package
code --install-extension .\ai-delivery-control-plane-0.1.0.vsix
```

Para depurar, abre `vscode-extension` como carpeta en VS Code y pulsa F5.
La ventana de desarrollo abrirá el repositorio padre. La extensión aparece en
la barra de actividad como **AI Delivery**.

## Uso

1. Inicia el backend y usa **Iniciar sesión** en la vista. El JWT se guarda en
   `SecretStorage`, separado por origen del backend. Cerrar sesión elimina la
   copia local, pero no revoca el JWT en el servidor.
2. Abre un archivo en un workspace local de confianza. La vista muestra el
   archivo, selección, diagnósticos y tamaño del `git diff` capturados. El
   contenido se envía únicamente después de confirmar el destino; revisa que
   no incluya secretos. Los archivos grandes y el diff se truncan, y se indica
   en la vista. Si Git falla, la vista muestra el error y se envía un diff vacío.
3. Escribe el ticket e inicia la ejecución. Los botones de aprobación/rechazo
   reanudan el SSE. El diseño se abre en una vista previa Markdown con Mermaid.
4. Revisa cada diff antes de aceptar. La aceptación aplica **y guarda** el
   archivo, incluidos sus cambios pendientes; la extensión pide confirmación.
   Se rechazan rutas fuera del workspace, enlaces que salgan de él, archivos
   nuevos que ya existan y bloques de búsqueda ausentes o ambiguos. Si el
   archivo cambia tras abrir el diff, hay que revisarlo de nuevo.

La paleta de comandos incluye **AI Delivery: Activar cuenta** y
**AI Delivery: Cambiar contraseña**, y el inicio de sesión admite una renovación
obligatoria de contraseña. Estos flujos requieren la API de identidad aislada,
que aún es experimental y no está conectada al backend principal; no están
disponibles con la autenticación demo actual. Los códigos y contraseñas se
introducen mediante cuadros protegidos de VS Code y no se guardan.

Los selectores de agente y modelo editan la configuración compartida del backend
para futuras ejecuciones; no son una selección temporal por ticket. La
extensión pide confirmación antes de guardar el cambio.

## Modo local

Activa **Modo Offline (Genkit Local)** o acepta el fallback cuando la
comprobación de salud del backend no responda. Instala y ejecuta Ollama en el
equipo de la extensión y descarga el modelo configurado, por ejemplo
`ollama pull qwen2.5-coder:7b`. El modo local genera diagnóstico y parches,
pero no ejecuta el workflow multiagente, MCP, RAG ni aprobaciones del servidor.
Si el modelo no produce el JSON esperado, se muestra un error y no se aplican
cambios. Se usa `genkitx-ollama`: el paquete `@genkit-ai/ollama` indicado en
el plan no está publicado en npm.

Para comprobar un modelo ya descargado con datos sintéticos:

```powershell
$env:TFM_OLLAMA_URL = 'http://127.0.0.1:11434'
$env:TFM_OLLAMA_MODEL = 'qwen2.5-coder:7b'
npm run test:live
```

Configuración `tfmAgents`:

- `backendUrl`: origen FastAPI; HTTP solo en localhost, HTTPS en otros hosts.
- `localOllamaModel`: modelo local, por defecto `qwen2.5-coder:7b`.
- `ollamaUrl`: origen HTTP local, por defecto `http://127.0.0.1:11434`.
- `offline`: selecciona el modo local.

El fallback se decide antes de enviar el ticket al backend, para evitar duplicar
una ejecución que ya haya comenzado. Una desconexión SSE posterior se notifica
como error; no se reenvía automáticamente a Ollama.
