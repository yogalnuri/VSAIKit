# Architecture Guide

This guide describes the legacy extension in `legacy-extension/src/`, not the
current backend, web application, or VS Code extension.

## Overview

This extension follows **Clean Architecture** principles, separating concerns into distinct layers with unidirectional dependencies.

## Layers

### 1. Presentation Layer (`legacy-extension/src/presentation/`)

**Responsibility**: User interaction and UI

- **Sidebar** (`sidebar/sidebarProvider.ts`)
  - Manages the sidebar webview
  - Handles user interactions in the sidebar
  - Communicates with Application layer

- **WebView** (`webview/webviewProvider.ts`)
  - Manages main webview panel
  - Presents detailed UI
  - Sends/receives messages

- **Commands** (`commands/commandRegistry.ts`)
  - Registers VS Code commands
  - Delegates to appropriate services
  - No business logic

**Key Principle**: Thin layer, no business logic

### 2. Application Layer (`legacy-extension/src/application/`)

**Responsibility**: Orchestrating use cases and business processes

- **Services** (`services/aiService.ts`)
  - `AIService` - Orchestrates AI operations
  - Depends on provider contracts, not concrete infrastructure
  - Handles errors and logging

- **DTOs** (`dto/`)
  - Data Transfer Objects
  - Shapes data for Presentation layer
  - Type-safe communication

**Key Principle**: Coordinates between layers, no low-level implementation details

### 3. Domain Layer (`legacy-extension/src/domain/`)

**Responsibility**: Pure business logic and domain models

- **Entities** (`entities/`)
  - Core business objects
  - Encapsulate domain rules

- **Value Objects** (`valueobjects/`)
  - Immutable objects
  - Define semantics of domain concepts

- **Repositories** (`repositories/`)
  - Interfaces only
  - Define data access contracts
  - Never concrete implementations

**Key Principle**: Independent of any framework or library

### 4. Infrastructure Layer (`legacy-extension/src/infrastructure/`)

**Responsibility**: External service integration

- **AI Providers** (`ai/`)
  - `BaseAIProvider` - Abstract base class
  - `MockAIProvider` - Mock implementation for testing
  - `AIProviderFactory` - Creates provider instances
  - Extensible for new providers

- **Configuration** (`config/`)
  - Reads configuration
  - Environment setup
  - Validation

- **Logger** (`logger/`)
  - Logging implementation
  - Could be extended to use external services

**Key Principle**: Implementation details of external services

### 5. Shared Layer (`legacy-extension/src/shared/`)

**Responsibility**: Cross-cutting utilities and types

- **Types** (`types/index.ts`)
  - Interfaces used across layers
  - Type definitions
  - No implementations

- **Constants** (`constants/index.ts`)
  - Global constants
  - Configuration keys
  - Command names

- **Utils** (`utils/`)
  - Helper functions
  - Utilities used by multiple layers

**Key Principle**: No business logic, only utilities

## Dependency Flow

```
┌─────────────────────────────────────────────────────┐
│ Presentation Layer                                  │
│ (Sidebar, WebView, Commands)                        │
└──────────────────┬──────────────────────────────────┘
                   │ depends on
                   ▼
┌─────────────────────────────────────────────────────┐
│ Application Layer                                   │
│ (Services, Use Cases, provider and logger ports)    │
└──────────────────┬──────────────────────────────────┘
                   │ depends on
┌──────────────────┐
│ Domain and shared│
│ contracts        │
└──────────────────┘

Infrastructure implements provider contracts; the composition root supplies
the concrete factory to the application. Neither domain nor application
imports infrastructure.
```

## Communication Patterns

### Presentation → Application

```typescript
// In the composition root, when AIService is wired into the UI:
const aiService = new AIService(AIProviderFactory.getInstance(), ExtensionLogger.getInstance());
// Pass aiService to the presentation component that needs it.
```

### Application → Domain

```typescript
// In AIService (Application)
const provider = this.factory.createProvider(config); // Injected contract
const completion = await provider.generateCompletion(prompt); // Provider contract
```

### Infrastructure → Application contracts

`AIProviderFactory` satisfies `IAIProviderFactory`, its providers implement
`IAIProvider` from shared types, and `ExtensionLogger` satisfies
`IAIServiceLogger`. The extension's current UI handlers are
placeholders; they do not yet create or use `AIService`.

### Backend

`backend/app/main.py` is the FastAPI composition root. The API layer provides
authentication, health and configuration CRUD; Pydantic schemas validate its
inputs and outputs. SQLAlchemy models, sessions and Alembic implement
persistence, and `LLMGateway` integrates LiteLLM. The current CRUD handlers
directly use SQLAlchemy and the gateway accepts an ORM model, so the backend
does not yet enforce strict Clean Architecture boundaries. Future business use
cases should depend on domain-owned ports rather than FastAPI, SQLAlchemy or
provider-specific types.

The backend LangGraph workflow currently orchestrates SQLAlchemy configuration
and execution records, `LLMGateway`, `RAGService`, and `MCPManager` directly.
Dependencies can be supplied for testing, but these concrete boundaries are
not yet domain-owned ports. Paused workflow state is stored in
`execution_runs.final_output_json`. The authenticated execution API streams
events over SSE, restricts history and approvals to the execution owner, and
closes each stream when the workflow pauses or completes.

## Adding New Features

### Example: Adding a New Command

1. **Create domain logic** (if needed)
2. **Create application service** to orchestrate
3. **Register command** in CommandRegistry
4. **Add to presentation layer** (sidebar/webview)

### Example: Adding a New AI Provider

1. Create provider in `legacy-extension/src/infrastructure/ai/newProvider.ts`
   ```typescript
   export class NewProvider extends BaseAIProvider { }
   ```

2. Register in `AIProviderFactory.instantiateProvider()`

3. Update constants in `legacy-extension/src/shared/constants/index.ts`

4. Add configuration in `package.json`

## Testing Strategy

- **Unit Tests**: Test individual services in isolation
- **Integration Tests**: Test layer interactions
- **Fixtures**: Mock data in `legacy-extension/src/tests/fixtures/`

## Extension Points

### Adding a Repository

1. Define interface in `legacy-extension/src/domain/repositories/`
2. Implement in `legacy-extension/src/infrastructure/`
3. Inject into services

### Adding Logging Destinations

1. Extend `ExtensionLogger`
2. Add new transport (file, remote, etc.)

### Adding Configuration

1. Add to `package.json` `configuration.properties`
2. Create getter in config service
3. Use in appropriate layer

## Best Practices

1. **Never bypass layers** - Always go through the dependency chain
2. **Keep Domain pure** - No VS Code API, no external calls
3. **Type everything** - Use TypeScript strict mode
4. **Single Responsibility** - Each class has one reason to change
5. **Dependency Injection** - Inject dependencies, don't create them
6. **Test in isolation** - Mock dependencies for unit tests

## Glossary

- **Entity**: Object with unique identity, lifecycle
- **Value Object**: Immutable, defined by its values
- **Service**: Stateless operations orchestrator
- **DTO**: Data Transfer Object for communication
- **Repository**: Data access abstraction
- **Factory**: Creates objects (providers, services)
