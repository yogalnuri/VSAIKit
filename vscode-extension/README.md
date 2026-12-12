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
code --install-extension .\ai-delivery-control-plane-0.1.0.vsix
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
4. **Instalar** copia agentes, skills, MCPs y prompts del proyecto descargado.
5. Elige los agentes que quieres usar y, si lo necesitas, edita sus prompts. Los
   cambios quedan guardados en el workspace, y puedes restaurar el original.
6. El chat envía el prompt del agente seleccionado al modelo local (Ollama vía
   Genkit). Puedes modificar el prompt antes de ejecutarlo.

La extensión es solo un cliente: no administra usuarios ni proyectos, solo
descarga e instala lo que el backend publica.

## Chat local

El chat requiere Ollama en el equipo de la extensión con el modelo configurado,
por ejemplo `ollama pull qwen2.5-coder:7b`. Se usa `genkitx-ollama`.

Configuración `argosAgents`:

- `backendUrl`: origen FastAPI; HTTP solo en localhost, HTTPS en otros hosts.
- `localOllamaModel`: modelo local, por defecto `qwen2.5-coder:7b`.
- `ollamaUrl`: origen HTTP local, por defecto `http://127.0.0.1:11434`.
