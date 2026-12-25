# Instrucciones del repositorio

## Estructura

- `backend/`: API FastAPI, `docker-compose.yml`, `init.sql`, `.env` y el panel Next.js en `backend/web/`.
- `vscode-extension/`: extensión de VS Code. Su manifiesto y scripts están en `vscode-extension/package.json`.
- `mobile-app/`: cliente móvil PWA.
- `docs/`: documentación generada.
- `scripts/`: comprobadores de arquitectura.

No hay `package.json` ni `tsconfig.json` en la raíz. Ejecuta los comandos de la extensión desde `vscode-extension/`.

## Comandos

- `npm ci` en `vscode-extension/` (usa `package-lock.json` de esa carpeta).
- `npm run compile`: TypeScript con `tsc --noEmit`.
- `npm run build`: bundle de producción en `dist/extension.js`.
- `npm test`: compila `tests/core.test.ts` con esbuild y lo ejecuta con `node --test`.
- `npm run package`: genera `argos.vsix`.
- `python scripts/check_architecture.py --self-test` y `node scripts/check-architecture.mjs --self-test` desde la raíz.

## Arquitectura

- Clean Architecture: presentación, aplicación, dominio, infraestructura y compartido.
- Los alias de importación `@presentation/*`, `@application/*`, `@domain/*`, `@infrastructure/*` y `@shared/*` están definidos en `vscode-extension/tsconfig.json`.
- `vscode-extension/src/extension.ts` es el punto de composición. Registra los disposables en `context.subscriptions`.
- El `.env` del backend se lee desde `backend/.env` (`backend/app/core/config.py`).
- Los identificadores de comandos y vistas deben coincidir entre `vscode-extension/package.json` y el código.
