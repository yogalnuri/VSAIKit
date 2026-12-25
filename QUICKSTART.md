# Inicio rápido

## 1. Backend

```bash
cp backend/.env.example backend/.env
docker compose -f backend/docker-compose.yml up -d
```

La API queda en `http://localhost:8000`. Para el modo de correo local añade `-f backend/docker-compose.local.yml`.

## 2. Extensión de VS Code

```bash
cd vscode-extension
npm ci
npm run build
```

Abre `vscode-extension/` en VS Code y pulsa `F5` para lanzar la extensión en modo depuración. La extensión lee sus variables de un fichero `.env`.

## 3. Comprobaciones

```bash
cd vscode-extension
npm run compile
npm test
```

Más detalles en [README.md](README.md) y [CONTRIBUTING.md](CONTRIBUTING.md).
