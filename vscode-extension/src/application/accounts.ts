import type { BackendClient, LoginResult, LoginStep } from '../domain/types';

export interface IdentityGateway {
  identify(origin: string, email: string): Promise<LoginStep>;
  login(origin: string, email: string, password: string): Promise<LoginResult>;
  activate(origin: string, token: string, password: string, email: string): Promise<void>;
  initialAdministrator(origin: string, email: string, password: string): Promise<void>;
  changePassword(origin: string, token: string, current: string, next: string): Promise<void>;
}

export interface TokenStore {
  read(origin: string): Promise<string | undefined>;
  save(origin: string, token: string): Promise<void>;
  remove(origin: string): Promise<void>;
}

export class AccountSession {
  constructor(
    private readonly gateway: IdentityGateway,
    private readonly tokens: TokenStore,
    private readonly createBackend: (origin: string, token: string) => BackendClient,
  ) {}

  identify(origin: string, email: string): Promise<LoginStep> {
    return this.gateway.identify(origin, email);
  }

  async login(origin: string, email: string, password: string): Promise<LoginResult> {
    const result = await this.gateway.login(origin, email, password);
    if (result.kind === 'access') await this.tokens.save(origin, result.token);
    else await this.tokens.remove(origin);
    return result;
  }

  saveAccessToken(origin: string, token: string): Promise<void> {
    return this.tokens.save(origin, token);
  }

  activate(origin: string, token: string, password: string, email: string): Promise<void> {
    return this.gateway.activate(origin, token, password, email);
  }

  initialAdministrator(origin: string, email: string, password: string): Promise<void> {
    return this.gateway.initialAdministrator(origin, email, password);
  }

  async requireToken(origin: string): Promise<string> {
    const token = await this.tokens.read(origin);
    if (!token) throw new Error('Inicia sesión en el backend antes de continuar.');
    return token;
  }

  async backend(origin: string): Promise<BackendClient> {
    return this.createBackend(origin, await this.requireToken(origin));
  }

  hasSession(origin: string): Promise<string | undefined> { return this.tokens.read(origin); }

  async changePassword(origin: string, current: string, next: string): Promise<void> {
    await this.gateway.changePassword(origin, await this.requireToken(origin), current, next);
    await this.tokens.remove(origin);
  }

  async changeExpiredPassword(origin: string, changeToken: string, current: string, next: string): Promise<void> {
    await this.gateway.changePassword(origin, changeToken, current, next);
    await this.tokens.remove(origin);
  }

  logout(origin: string): Promise<void> { return this.tokens.remove(origin); }
}
