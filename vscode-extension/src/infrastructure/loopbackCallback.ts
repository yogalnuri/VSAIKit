import { readFile } from 'node:fs/promises';
import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import argosLogo from '../../media/argos-logo.png';
import type { LoopbackCallback, SsoEnvironment } from '../application/sso';

const TIMEOUT_MS = 180_000;
const BACKGROUND_FILES = { light: 'background-light.png', dark: 'background-dark.png' } as const;

type BackgroundImages = Record<keyof typeof BACKGROUND_FILES, string>;

async function loadBackgroundImages(mediaDir: string): Promise<BackgroundImages> {
  const entries = await Promise.all(
    Object.entries(BACKGROUND_FILES).map(async ([mode, file]) => {
      try {
        const image = await readFile(path.join(mediaDir, file));
        return [mode, `url("data:image/png;base64,${image.toString('base64')}") center / cover fixed no-repeat`];
      } catch {
        return [mode, 'none'];
      }
    })
  );
  return Object.fromEntries(entries) as BackgroundImages;
}

const SUCCESS_PAGE = (logoDataUrl: string, backgrounds: BackgroundImages): string => `<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Argos</title>
  <style>
    body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 2.5rem 1rem; box-sizing: border-box; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background: #e4effa ${backgrounds.light}; color: #0f172a; }
    .card { width: 100%; max-width: 28rem; text-align: center; }
    .logo { width: 6rem; height: 6rem; margin: 0 auto 1rem; display: block; border-radius: 1.5rem; box-shadow: 0 10px 15px -3px rgb(0 0 0 / .2); }
    .eyebrow { margin: 0; font-size: .875rem; font-weight: 500; letter-spacing: .05em; color: #4f46e5; }
    h1 { margin: .75rem 0 0; font-size: 1.875rem; font-weight: 600; letter-spacing: -.02em; }
    .panel { margin-top: 2rem; padding: 1.25rem; border: 1px solid #e2e8f0; border-radius: .75rem; background: #fff; box-shadow: 0 20px 25px -5px rgb(0 0 0 / .1); }
    .panel p { margin: 0; font-size: .875rem; color: #475569; }
    .ok { display: inline-block; margin-bottom: .75rem; color: #16a34a; font-weight: 600; font-size: .875rem; }
    @media (prefers-color-scheme: dark) {
      body { background: #001735 ${backgrounds.dark}; color: #f1f5f9; }
      .eyebrow { color: #a5b4fc; }
      .panel { background: #0f172a; border-color: #1e293b; }
      .panel p { color: #94a3b8; }
    }
  </style>
</head>
<body>
  <main class="card">
    <img class="logo" src="${logoDataUrl}" alt="Logo de Argos">
    <p class="eyebrow">ARGOS</p>
    <h1>Sesión iniciada</h1>
    <section class="panel">
      <span class="ok">✔ Inicio de sesión completado</span>
      <p>Puedes cerrar esta ventana y volver a VS Code.</p>
    </section>
  </main>
</body>
</html>`;

export function createLoopbackCallbackListener(mediaDir: string): SsoEnvironment['listen'] {
  return () =>
    new Promise<LoopbackCallback>((resolve, reject) => {
      let settle: (params: URLSearchParams) => void = () => undefined;
      let fail: (error: Error) => void = () => undefined;
      const received = new Promise<URLSearchParams>((res, rej) => {
        settle = res;
        fail = rej;
      });
      received.catch(() => undefined);

      const server: Server = createServer((request, response) => {
        const url = new URL(request.url ?? '/', 'http://127.0.0.1');
        if (url.pathname !== '/callback') {
          response.writeHead(404).end();
          return;
        }
        loadBackgroundImages(mediaDir)
          .then((backgrounds) => {
            response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
            response.end(SUCCESS_PAGE(argosLogo, backgrounds));
            settle(url.searchParams);
          })
          .catch(reject);
      });

      server.on('error', reject);
      server.listen(0, '127.0.0.1', () => {
        const { port } = server.address() as AddressInfo;
        const timer = setTimeout(
          () => fail(new Error('El inicio de sesión SSO caducó.')),
          TIMEOUT_MS
        );
        resolve({
          redirectUri: `http://127.0.0.1:${port}/callback`,
          wait: () => received,
          close: () => {
            clearTimeout(timer);
            server.close();
          },
        });
      });
    });
}
