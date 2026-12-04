const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isAllowedExecutionRoute(method: string, path: string[]): boolean {
  const [, id, action] = path;
  if (path.length === 1) return method === "GET";
  if (path.length === 2 && id === "stream") return method === "POST";
  return uuid.test(id) && (
    (path.length === 2 && method === "GET") ||
    (path.length === 3 && action === "events" && method === "GET") ||
    (path.length === 3 && action === "approve" && method === "POST")
  );
}

// Only operations required by the mobile plan. Authorization remains in FastAPI.
export function isAllowedBackendRoute(method: string, path: string[]): boolean {
  if (path.some((part) => !part || part === "." || part === ".." ||
    part.includes("/") || part.includes("\\") || part.includes("%"))) return false;
  const [resource, id] = path;
  if (resource === "agents") {
    return (path.length === 1 && method === "GET") ||
      (path.length === 2 && uuid.test(id) && (method === "GET" || method === "PATCH"));
  }
  if (resource === "models") {
    return method === "GET" &&
      (path.length === 1 || (path.length === 2 && uuid.test(id)));
  }
  if (resource === "knowledge") {
    return path.length === 2 && id === "search" && method === "GET";
  }
  if (resource === "executions") {
    return isAllowedExecutionRoute(method, path);
  }
  return false;
}
