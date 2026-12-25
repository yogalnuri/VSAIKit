# Índice del repositorio

| Carpeta | Contenido |
|---|---|
| [backend/](backend/) | API FastAPI, `docker-compose.yml` y `docker-compose.local.yml`, `init.sql`, `.env.example` y el panel web Next.js en [backend/web/](backend/web/) |
| [vscode-extension/](vscode-extension/) | Extensión de VS Code (`package.json`, scripts y `.vscode/` de lanzamiento) |
| [mobile-app/](mobile-app/) | Cliente móvil (PWA) |
| [docs/](docs/) | Documentación generada de la aplicación |
| [scripts/](scripts/) | Comprobadores de arquitectura (`check_architecture.py`, `check-architecture.mjs`) |
| [.github/](.github/) | Workflows de CI y agentes de Copilot |

Documentos de raíz: [README.md](README.md), [QUICKSTART.md](QUICKSTART.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md).

Comandos principales:

```bash
# Backend (desde la raíz)
docker compose -f backend/docker-compose.yml up -d

# Extensión de VS Code
cd vscode-extension && npm ci && npm run compile && npm test
```
