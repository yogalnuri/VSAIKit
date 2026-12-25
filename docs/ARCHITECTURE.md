# Guía de arquitectura

Esta guía describe los límites de dependencia del monorepo.

## Límites del monorepo

| Área | Capas internas | Adaptadores externos y composición |
| --- | --- | --- |
| Backend | `app/domain`, `app/application`: reglas, DTOs y puertos tipados | SQLAlchemy, FastAPI, almacenamiento de identidad, clientes LLM/MCP y composición explícita |
| Web (`backend/web`) | `src/domain`, `src/application`: contratos y casos de uso | Adaptadores HTTP en `src/infrastructure`, componentes React y proveedores de composición |
| Mobile PWA (`mobile-app`) | `src/domain`, `src/application/control-plane.ts` | Adaptador `httpControlPlane`; `src/composition` entrega la instancia a presentación |
| VS Code (`vscode-extension`) | `src/domain`, `src/application`: contratos de ejecución y cuentas | Proveedores, adaptadores de editor/espacio de trabajo y logging; `src/extension.ts` los conecta |

El dominio no importa aplicación ni capas externas. La aplicación depende solo del
dominio y de contratos neutros. La infraestructura implementa esos contratos sin
importar presentación ni la raíz de composición. La presentación recibe instancias
de aplicación en lugar de construir clientes HTTP o de IA.

Los manejadores de rutas, el registro de VS Code y los proveedores de React son
adaptadores externos; la inyección de dependencias pertenece a la composición.

## Comprobaciones automáticas

Desde la raíz del repositorio:

```sh
python scripts/check_architecture.py --self-test
node scripts/check-architecture.mjs --self-test
```

Estas comprobaciones basadas en AST inspeccionan las importaciones de Python y
TypeScript sin cargar el backend ni contactar proveedores. Rechazan dependencias
hacia fuera desde capas internas, adaptadores concretos y E/S de red directa en la
presentación TypeScript, y construcción de SQL en los módulos de transporte del
backend. Un resultado correcto protege la dirección de dependencias, pero no
demuestra por sí solo la corrección de las reglas de negocio ni la autorización.

## Backend

`backend/app/main.py` es la raíz de composición de FastAPI. La capa API ofrece
autenticación, salud y CRUD de configuración; los esquemas Pydantic validan entradas
y salidas. `backend/app/composition.py` entrega repositorios, transacciones y
gateways concretos a los casos de uso de aplicación.

Los módulos de aplicación poseen las políticas:

- `projects`: asignaciones de proyecto, configuración efectiva y permisos.
- `identity_management`, `invitations`, `configuration_access` y `skill_management`: identidad, roles y alcances.
- `agents`, `prompts` y `resource_lifecycle`: plantillas, versiones y decisiones de ciclo de vida.
- `model_catalogs` y `mcp_catalog`: sincronización de catálogos, conservando modelos retirados.
- `workflow`, `workflow_authorization` y `workflow_topology`: aprobaciones, transiciones y orquestación.
- Los casos de uso RAG dependen de puertos de almacenamiento y embeddings, no de SQLAlchemy ni FastEmbed.

SQLAlchemy, sesiones de base de datos, SDKs de proveedores, LangGraph, MCP y SMTP
viven en la infraestructura externa. `app/models` y `app/schemas` siguen siendo
artefactos de persistencia y HTTP; ni dominio ni aplicación los importan.

El estado de los flujos pausados se guarda en `execution_runs.final_output_json`.
La API de ejecución sigue emitiendo eventos por SSE y restringe el historial y las
aprobaciones al propietario de la ejecución.

## Extensión VS Code

`vscode-extension/src/` separa las capas así:

- **presentation/**: paneles, barra de estado y actividad de VS Code. Sin lógica de negocio.
- **application/**: casos de uso (SSO, cuentas, proyectos).
- **domain/**: tipos y reglas puras.
- **infrastructure/**: logger, `.env`, PKCE, callback loopback y almacenamiento de proyectos.
- **providers/**: adaptadores de proveedores de IA (backend, Genkit local, Copilot).

Los alias `@presentation/*`, `@application/*`, `@domain/*`, `@infrastructure/*` y `@shared/*`
se definen en `vscode-extension/tsconfig.json`. Los disposables se registran en
`context.subscriptions`, y los identificadores de comandos y vistas deben coincidir
entre `vscode-extension/package.json` y el código.

## Mapa de dependencias

```
Presentación ──► Aplicación ──► Dominio
                     ▲
Infraestructura / adaptadores implementan los contratos de aplicación.
La composición (raíces de main.py, extension.ts, composition.py) los conecta.
```
