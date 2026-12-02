import "server-only";

export class BackendConfigError extends Error {}

function apiBase(): string {
  // Read at request time, including in an already-built server deployment.
  const key = ["NEXT", "PUBLIC", "API", "URL"].join("_");
  const raw = process.env[key] ?? "http://localhost:8000/api/v1";
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new BackendConfigError("NEXT_PUBLIC_API_URL no es una URL válida.");
  }
  const localHttp = url.protocol === "http:" &&
    ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (
    (url.protocol !== "https:" && !localHttp) ||
    url.username || url.password || url.search || url.hash ||
    url.pathname.replace(/\/+$/, "") !== "/api/v1"
  ) {
    throw new BackendConfigError(
      "NEXT_PUBLIC_API_URL debe terminar en /api/v1 y usar HTTPS o HTTP local, sin credenciales ni parámetros.",
    );
  }
  return url.origin + "/api/v1";
}

export function backendRequest(path: string, init: RequestInit): Promise<Response> {
  return fetch(`${apiBase()}${path}`, {
    ...init,
    cache: "no-store",
    redirect: "error",
    signal: init.signal ?? AbortSignal.timeout(10000),
  });
}
