import type { AccountSession } from './accounts';
import type { SsoLogin } from './sso';

export interface SidebarDependencies {
  accounts: AccountSession;
  sso: SsoLogin;
  logger: { error(message: string): void };
  origin(): string;
}
