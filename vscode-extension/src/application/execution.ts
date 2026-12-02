import { ExecutionProvider, WorkflowEvent, WorkspaceContext } from '../domain/types';

export interface ExecutionDependencies {
  backendHealth(): Promise<number | undefined>;
  confirmLocalFallback(): Promise<boolean>;
  backend(): Promise<ExecutionProvider>;
  local(): ExecutionProvider;
}

export async function execute(
  dependencies: ExecutionDependencies,
  offline: boolean,
  ticket: string,
  context: WorkspaceContext,
  onEvent: (event: WorkflowEvent) => Promise<void>,
): Promise<void> {
  if (offline) {
    await dependencies.local().start(ticket, context, onEvent);
    return;
  }

  const status = await dependencies.backendHealth();
  if (status !== undefined && (status < 200 || status >= 300) && status !== 503) {
    throw new Error(`La comprobación del backend falló (HTTP ${status}).`);
  }
  if (status === undefined || status === 503) {
    if (!await dependencies.confirmLocalFallback()) {
      throw new Error('Ejecución cancelada: backend no disponible.');
    }
    await dependencies.local().start(ticket, context, onEvent);
    return;
  }
  await (await dependencies.backend()).start(ticket, context, onEvent);
}
