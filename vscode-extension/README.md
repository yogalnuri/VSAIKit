# Argos para VS Code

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
la barra de actividad como **Argos**.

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
   Los proveedores de IA asignados al proyecto aparecen en el selector de proveedor
   de la tarjeta. Si el elegido no está conectado, aparece el botón **Conectar** junto a él. Al pulsarlo
   (o **Aprobar** en el paso de instalación) la extensión pide lo que necesita
   el tipo de acceso: API key (se guarda en el almacén seguro de VS Code),
   sesión de GitHub (Copilot), región de AWS para Bedrock, endpoint de Foundry
   o `GOOGLE_CLOUD_PROJECT` para Vertex. Después verifica la conexión. Solo los
   proveedores conectados listan modelos y reciben mensajes del chat. Si un
   proveedor se quita del proyecto, sus modelos dejan de aparecer.
6. En la tarjeta del proyecto instalado eliges el **proveedor de IA** (solo los asignados al proyecto)
   y el **modelo** de ese proveedor, en una misma fila. La extensión comprueba la versión publicada al
   instalar; si el backend añadió proveedores o agentes, aparece **Actualizar proyecto**. La sección de chat
   solo muestra la elección del agente con el que quieres hablar.

Para cambiar de proyecto, ejecuta **Argos: Eliminar proyecto local** en
la paleta de comandos y confirma la eliminación. Las respuestas Markdown no se
eliminan. Para cambiar el destino de respuestas utiliza **Argos: Cambiar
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

## Proveedores de IA

El chat usa los proveedores que el backend asigna al proyecto. El catálogo de
conectores está en `src/domain/providerCatalog.ts` y cada proveedor se conecta así:

- **Genkit nativo:** Google AI Studio (`@genkit-ai/google-genai`), Google Vertex AI
  (`@genkit-ai/vertexai`) y Ollama (`genkitx-ollama`).
- **Genkit OpenAI-compatible** (`@genkit-ai/compat-oai`) con endpoint fijo: OpenAI,
  OpenRouter, Together, Groq, Fireworks, DeepSeek, Mistral, xAI, Cohere, NVIDIA NIM,
  Hugging Face y Vercel AI Gateway. Las claves solo se envían a ese endpoint.
- **SDK oficiales:** Anthropic (`@anthropic-ai/sdk`, clave guardada en la extensión),
  Amazon Bedrock (AWS SDK v3: `@aws-sdk/client-bedrock` y `@aws-sdk/client-bedrock-runtime`)
  y Microsoft Foundry (`@azure/ai-projects` con `@azure/identity`).
- **Temperatura:** se envía a los proveedores compatibles. Con Anthropic no se envía porque la API
  Messages actual no la acepta en el SDK usado; la vista de chat muestra el aviso correspondiente.
- **GitHub Copilot** mediante el Copilot SDK y **LM Studio** (servidor local). Si LM Studio tiene
  la autenticación activada, «Conectar» pide su token de API; también se guarda con el comando
  «Argos: Configurar API key del proveedor de IA».

Las API keys se guardan con «Argos: Configurar API key del proveedor de IA». Vertex AI no
usa clave: configura en `vscode-extension/.env` `GOOGLE_CLOUD_PROJECT` y, opcionalmente,
`GOOGLE_CLOUD_LOCATION` (por defecto `us-central1`). Usa las credenciales de Application Default
Credentials del equipo (`gcloud auth application-default login`) para conectar y listar los
modelos de Google disponibles en esa ubicación.

Bedrock necesita en `vscode-extension/.env` `AWS_REGION` y, opcionalmente, `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY` y `AWS_SESSION_TOKEN`; sin claves usa la cadena de credenciales de AWS
del equipo. Foundry necesita `AZURE_AI_PROJECT_ENDPOINT` (endpoint del proyecto) y usa Entra ID
mediante `DefaultAzureCredential`. El chat envía a Foundry el nombre del despliegue como modelo.

Para cambiar de proveedor, actualiza su asignación en el backend del proyecto y descarga de
nuevo el proyecto en la extensión. Si un proveedor se quita del proyecto, sus modelos dejan
de listarse y un chat que lo siguiera usando muestra un error para elegir otro modelo.

**Proxy de VS Code.** VS Code resuelve el proxy del sistema antes de cada conexión de una
extensión. Si no responde en 5 s, la lista de modelos se pide con conexión directa y, si esta
funciona, el chat basado en `fetch` (Genkit y Anthropic) también la usa hasta reiniciar.

Microsoft Copilot (`microsoft_copilot`) usa el mismo conector que GitHub Copilot: el Copilot SDK
de [microsoft/copilot-sdk](https://github.com/microsoft/copilot-sdk), con la sesión de GitHub de VS Code.


## Chat local

El chat con Ollama requiere Ollama en el equipo de la extensión con el modelo asignado
al agente ya instalado, por ejemplo `ollama pull qwen2.5-coder:7b`.
Usa las instrucciones y skills descargadas con `genkitx-ollama`.

Configuración `argosAgents`:

- `backendUrl`: origen FastAPI; HTTP solo en localhost, HTTPS en otros hosts.
- `localOllamaModel`: modelo de respaldo solo para instalaciones antiguas.
- `ollamaUrl`: origen HTTP local, por defecto `http://127.0.0.1:11434`.
