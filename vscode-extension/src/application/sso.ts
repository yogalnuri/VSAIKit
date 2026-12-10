import type { SsoProvider } from '../domain/types';

export interface SsoGateway {
  providers(origin: string): Promise<SsoProvider[]>;
  start(
    origin: string,
    request: { provider: string; codeChallenge: string; returnUri: string }
  ): Promise<string>;
  exchange(origin: string, code: string, codeVerifier: string): Promise<string>;
}

export interface LoopbackCallback {
  readonly redirectUri: string;
  wait(): Promise<URLSearchParams>;
  close(): void;
}

export interface PkceFactory {
  (): { verifier: string; challenge: string };
}

export interface SsoEnvironment {
  listen(): Promise<LoopbackCallback>;
  openExternal(url: string): Promise<void>;
  createPkce: PkceFactory;
}

export class SsoLogin {
  constructor(
    private readonly gateway: SsoGateway,
    private readonly environment: SsoEnvironment
  ) {}

  providers(origin: string): Promise<SsoProvider[]> {
    return this.gateway.providers(origin);
  }

  async signIn(origin: string, provider: string): Promise<string> {
    const { verifier, challenge } = this.environment.createPkce();
    const callback = await this.environment.listen();
    try {
      const authorizationUrl = await this.gateway.start(origin, {
        provider,
        codeChallenge: challenge,
        returnUri: callback.redirectUri,
      });
      await this.environment.openExternal(authorizationUrl);
      const code = (await callback.wait()).get('code');
      if (!code) throw new Error('El inicio de sesión SSO no devolvió un código.');
      return await this.gateway.exchange(origin, code, verifier);
    } finally {
      callback.close();
    }
  }
}
