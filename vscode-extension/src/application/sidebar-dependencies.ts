import type { AccountSession } from './accounts';
import type { ExecutionProvider, FilePatch, WorkspaceContext } from '../domain/types';

export interface EditorPort {
  clear(): void;
  preview(patch: FilePatch, root: string): Promise<void>;
  accept(): Promise<void>;
  openDesign(value: unknown): Promise<void>;
}

export interface SidebarDependencies {
  accounts: AccountSession;
  editor: EditorPort;
  logger: { error(message: string): void };
  origin(): string;
  collectContext(): Promise<WorkspaceContext>;
  local(): ExecutionProvider;
  backendHealth(): Promise<number | undefined>;
}
