# AI VS Code Extension

Professional VS Code extension with Clean Architecture, TypeScript, and Genkit AI integration foundation.

## AI Delivery Control Plane

The repository also contains a FastAPI backend and PostgreSQL 16 with pgvector.
Install Docker with the Compose plugin and start the Docker service. From the
repository root, copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
docker compose up --build -d
```

This is a development configuration: the database uses the example credentials
and both ports are published on all host interfaces. If changing the database
credentials, update the database service and its healthcheck in
`docker-compose.yml`, the PostgreSQL settings in `.env`, and `DATABASE_URL`
consistently. Replace the example JWT
secret before production use. Configure an LLM provider when needed. Compose passes `.env` to the
backend; startup uses `DATABASE_URL` to migrate and seed the database.

The API responds at `http://127.0.0.1:8000/` and its documentation is at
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
the Groq configuration and their corresponding prompt; no MCP tools are granted
to them by default. LLM keys and the example MCP server must be configured
before use. The example MCP command expects Node.js and `/workspace`; neither
is provisioned in the backend image. Do not expose this development setup or
use the demo account in production.

### Authentication and LLM gateway

`POST /api/v1/auth/login` accepts JSON with `email` and `password`, or an
OAuth2 form with `username` (the email) and `password`. Use the returned bearer
token with `GET /api/v1/auth/me`. `/` and `/api/v1/health` are public; the
configuration endpoints require a token. Configure a private
`JWT_SECRET_KEY` and the desired token lifetime in `.env`. The example secret
and demo account are insecure, and this development setup has no login rate
limiting; do not expose it or use it in production.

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

Run the backend tests against the running Docker services with
`docker compose exec backend pytest -v`. Database tests use isolated,
transactionally rolled-back schemas.

Stop the containers with `docker compose down`; data remains in the
`pgdata` volume. A previous `postgres_data` volume is not automatically
migrated to `pgdata`. The initialization script runs only when creating an
empty volume. If reusing an existing volume without the extension, create it in
the configured database with `CREATE EXTENSION IF NOT EXISTS vector;`. Changing
PostgreSQL settings does not modify existing credentials or databases.
Agent execution and MCP tool execution are not yet implemented.

## Features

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
src/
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

#### 1. **Presentation Layer** (`src/presentation/`)
- Handles all UI interactions (sidebar, webview, commands)
- No business logic
- Delegates to Application layer

#### 2. **Application Layer** (`src/application/`)
- Orchestrates business processes
- Contains use cases and services
- Coordinates between Presentation and Domain layers

#### 3. **Domain Layer** (`src/domain/`)
- Pure business logic
- Entities, value objects, and repository interfaces
- No external dependencies

#### 4. **Infrastructure Layer** (`src/infrastructure/`)
- External service integrations (AI providers, logging, config)
- Implements domain repository interfaces
- Handles external communication

#### 5. **Shared Layer** (`src/shared/`)
- Cross-cutting utilities, types, and constants
- Logging, type definitions
- No business logic

## AI Provider Integration

The extension uses an abstraction for AI providers, making it easy to add new ones.

### Current Providers

- **Mock Provider** - For development and testing (default)

### Adding a New Provider

1. Create a new provider in `src/infrastructure/ai/`:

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

- Unit tests: `src/tests/unit/`
- Integration tests: `src/tests/integration/`
- Test fixtures: `src/tests/fixtures/`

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
- `@presentation/*` → `src/presentation/*`
- `@application/*` → `src/application/*`
- `@domain/*` → `src/domain/*`
- `@infrastructure/*` → `src/infrastructure/*`
- `@shared/*` → `src/shared/*`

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
