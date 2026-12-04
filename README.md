# AI VS Code Extension

Professional VS Code extension with Clean Architecture, TypeScript, and Genkit AI integration foundation.

## Copilot agent for the TFM

Select **TFM Architect & FullStack Agent** in the VS Code Chat agent picker
before requesting work on a development plan. Its workspace definition is in
`.github/agents/tfm-architect.agent.md`.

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
docker compose exec db psql -U postgres -d tfm_agents -c "\dt"
```

Alembic enables the `vector` extension if needed; the migration database user
must have permission to create it. SQLAlchemy column defaults are applied by
the ORM, not by direct SQL inserts. The initial migration creates seven
application tables and Alembic's version table. Prompt slug/version pairs must
be unique; the timestamp/version migration will fail without changing data if
an existing database already contains duplicates.

The development seed creates `demo@tfm-ai.dev` with the public demo password
`DemoTFM2026!`, three LLM configurations, four prompts, one example MCP server,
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

Las invitaciones son de un solo uso y caducan a las 24 horas. Las contraseñas
requieren al menos seis caracteres, mayúscula, minúscula, número y carácter
especial no blanco, con un máximo de 72 bytes UTF-8; deben renovarse cada
90 días. Las skills se almacenan como datos y no ejecutan sus scripts.
El conocimiento global carece de aislamiento por grupo: solo los administradores
pueden gestionarlo o consultarlo; las ejecuciones de gestores y developers no
lo utilizan. Las llamadas externas ya iniciadas no pueden revocarse.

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
are masked as `********` in API responses. An update containing that marker
preserves an existing value; omit a key from `env_vars_json` to remove it.
Do not store production secrets in this development setup.

### MCP discovery

`POST /api/v1/mcp-servers/{id}/discover` connects to an active stdio or SSE
server, returns its tools with descriptions and input schemas, and **replaces
the server's enabled tool list with every discovered tool**. Review and restrict
that list afterwards through the MCP server update endpoint. The backend MCP
manager executes only tools in that list, with a 30-second operation timeout;
the knowledge agent also enforces its assigned servers and approval setting.

The example filesystem server downloads its npm package on first use and
accesses `/workspace` inside the container, which is empty and is not mounted
to the host by default. Mount only a deliberately selected workspace if needed.
Configured environment variables are passed to stdio processes, not to SSE
servers. Tool output and descriptions come from the server and are untrusted.

**Security:** discovering a stdio server starts its configured command with the
backend's privileges, and an SSE URL can reach backend-accessible networks.
Any authenticated user can change these settings and run discovery. The demo
account, unrestricted commands, and plaintext MCP credentials make this setup
unsuitable for production or exposure to untrusted users.

### Knowledge base (RAG)

The authenticated `POST /api/v1/knowledge/ingest` accepts JSON
`{"source_name": "architecture.md", "content": "..."}` or multipart form
data with a UTF-8 `file` ending in `.md` or `.txt` (maximum 2 MiB).
Text is split into 800-character chunks with 100-character overlap. Repeated
uploads append chunks; `DELETE /api/v1/knowledge/{source_name}` removes all
chunks for that source. Search with `GET /api/v1/knowledge/search?q=...&top_k=5`;
results include the cosine similarity `score` (higher is more similar).
All knowledge is shared between authenticated users.

FastEmbed loads `BAAI/bge-small-en-v1.5` on the first ingestion or search.
The first request requires network access to download the model and can take
longer; embeddings subsequently run locally on CPU without an embedding API key.
If the model cannot be loaded, the API reports an error instead of storing
incomplete chunks. Mount a persistent FastEmbed cache if model downloads should
survive container recreation.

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
- Logging, type definitions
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
