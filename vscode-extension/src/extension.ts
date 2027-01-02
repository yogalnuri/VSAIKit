import * as path from 'node:path';
import * as vscode from 'vscode';
import { ExtensionLogger } from './infrastructure/logger';
import { AccountPanel } from './presentation/accountPanel';
import { createOpenPanelButton } from './presentation/statusBarButton';
import { registerActivityBarEntry } from './presentation/activityBarEntry';
import { ProjectsPanel } from './presentation/projectsPanel';
import { AccountSession } from './application/accounts';
import { ProjectsService, type ProjectsBackend } from './application/projects';
import { responseDirectory } from './domain/projects';
import { type RetiredModel } from './domain/retiredModels';
import { SsoLogin } from './application/sso';
import { createLoopbackCallbackListener } from './infrastructure/loopbackCallback';
import { createPkcePair } from './infrastructure/pkce';
import { WorkspaceProjectStore } from './infrastructure/workspaceProjectStore';
import { readEnvFile } from './infrastructure/envFile';
import {
  activateAccount,
  backendOrigin,
  BackendProvider,
  SessionExpiredError,
  changePassword,
  identify,
  initialAdministrator,
  login,
  ssoExchange,
  ssoProviders,
  ssoStart,
  tokenKey,
} from './providers/backendProvider';
import { RagClient } from './providers/ragClient';
import { LocalGenkitProvider } from './providers/localGenkitProvider';
import {
  apiKeySecretName,
  GenkitCloudAdapter,
  ModelRouter,
  OllamaAdapter,
  OpenAiCompatibleAdapter,
} from './providers/modelAdapters';
import { CopilotAdapter } from './providers/copilotAdapter';
import { AnthropicSdkAdapter } from './providers/anthropicSdkAdapter';
import { BedrockAdapter } from './providers/bedrockAdapter';
import { FoundryAdapter } from './providers/foundryAdapter';
import { apiKeyProviders } from './domain/providerCatalog';
import { PROVIDER_SETTING_PROMPTS, connectProvider } from './providers/providerConnector';

const providerSettingKey = (name: string): string => `argosAgents.setting.${name}`;
const RETIRED_MODELS_KEY = 'argosAgents.retiredModels';

export function activate(context: vscode.ExtensionContext): void {
  const logger = ExtensionLogger.getInstance();
  const origin = () =>
    backendOrigin(
      vscode.workspace
        .getConfiguration('argosAgents')
        .get<string>('backendUrl', 'http://127.0.0.1:8001')
    );
  const accounts = new AccountSession(
    { identify, login, activate: activateAccount, initialAdministrator, changePassword },
    {
      read: async (url) => context.secrets.get(tokenKey(url)),
      save: async (url, token) => {
        await context.secrets.store(tokenKey(url), token);
      },
      remove: async (url) => {
        await context.secrets.delete(tokenKey(url));
      },
    }
  );
  const sso = new SsoLogin(
    { providers: ssoProviders, start: ssoStart, exchange: ssoExchange },
    {
      listen: createLoopbackCallbackListener(path.join(context.extensionPath, 'media')),
      openExternal: async (url) => {
        if (!(await vscode.env.openExternal(vscode.Uri.parse(url))))
          throw new Error('No se pudo abrir el navegador para el inicio de sesión SSO.');
      },
      createPkce: createPkcePair,
    }
  );
  const local = () => {
    const config = vscode.workspace.getConfiguration('argosAgents');
    return new LocalGenkitProvider(
      config.get<string>('localOllamaModel', 'qwen2.5-coder:7b'),
      config.get<string>('ollamaUrl', 'http://127.0.0.1:11434')
    );
  };
  /** The `.env` values, with settings captured during provider connection taking precedence. */
  const extensionEnv = async (): Promise<Record<string, string>> => {
    const env = await readEnvFile(path.join(context.extensionPath, '.env'));
    for (const { name } of Object.values(PROVIDER_SETTING_PROMPTS)) {
      const value = context.globalState.get<string>(providerSettingKey(name));
      if (value) env[name] = value;
    }
    return env;
  };
  const chatRouter = new ModelRouter(
    [
      new OllamaAdapter(
        (system, messages, model) => local().chat(system, messages, model),
        () => vscode.workspace.getConfiguration('argosAgents').get<string>('ollamaUrl', 'http://127.0.0.1:11434')
      ),
      new CopilotAdapter((message) => logger.info(`Argos: ${message}`)),
      new GenkitCloudAdapter({ env: extensionEnv }),
      new AnthropicSdkAdapter(),
      new BedrockAdapter({ env: extensionEnv }),
      new FoundryAdapter({ env: extensionEnv }),
      new OpenAiCompatibleAdapter(),
    ],
    {
      get: async (kind) => {
        logger.info(`Argos: leyendo la clave del proveedor ${kind}`);
        const key = await context.secrets.get(apiKeySecretName(kind));
        logger.info(`Argos: clave del proveedor ${kind} leída`);
        return key;
      },
    }
  );
  const withSession = async <T>(call: (token: string) => Promise<T>): Promise<T> => {
    try {
      return await call(await accounts.requireToken(origin()));
    } catch (error) {
      if (error instanceof SessionExpiredError) {
        await accounts.logout(origin());
        account.signIn();
      }
      throw error;
    }
  };
  const backend: ProjectsBackend = {
    listAccessible: () =>
      withSession((token) => new BackendProvider(origin(), token).listAccessible()),
    projectBundle: (projectId) =>
      withSession((token) => new BackendProvider(origin(), token).projectBundle(projectId)),
    projectWorkflows: (projectId) =>
      withSession((token) => new BackendProvider(origin(), token).projectWorkflows(projectId)),
    ingestRagDocument: (projectId, fileName, content) =>
      withSession(async (token) => {
        const access = await new BackendProvider(origin(), token).ragAccess(projectId);
        return new RagClient().ingest(access, fileName, content);
      }),
    searchRag: (projectId, query, limit) =>
      withSession(async (token) => {
        const access = await new BackendProvider(origin(), token).ragAccess(projectId);
        return new RagClient().search(access, query, limit);
      }),
    recordRagTurn: (projectId, turn) =>
      withSession(async (token) => {
        const access = await new BackendProvider(origin(), token).ragAccess(projectId);
        return new RagClient().recordTurn(access, turn);
      }),
  };
  const service = new ProjectsService(
    backend,
    new WorkspaceProjectStore(() => vscode.workspace.workspaceFolders?.[0]?.uri.fsPath),
    {
      chat: (system, messages, model, provider, runtime) => {
        logger.info(`Argos: chat con ${provider?.kind ?? 'local'} / ${model?.model_identifier ?? 'sin modelo'}`);
        return model && provider
          ? chatRouter.chat(system, messages, model, provider, runtime)
          : local().chat(system, messages);
      },
      connect: (provider) =>
        connectProvider(
          provider,
          {
            getSecret: async (name) => context.secrets.get(name),
            storeSecret: async (name, value) => context.secrets.store(name, value),
            getSetting: (name) => context.globalState.get<string>(providerSettingKey(name)),
            storeSetting: async (name, value) => {
              await context.globalState.update(providerSettingKey(name), value);
            },
            askText: (title, placeHolder, password) =>
              Promise.resolve(
                vscode.window.showInputBox({ title, placeHolder, password, ignoreFocusOut: true, prompt: title })
              ),
            signInGitHub: async () => {
              await vscode.authentication.getSession('github', ['user:email'], { createIfNone: true });
            },
          },
          (item) => chatRouter.verify(item, undefined)
        ),
      verify: (provider) => chatRouter.verify(provider, undefined),
      listModels: (provider) => chatRouter.listModels(provider),
    },
    () => readEnvFile(path.join(context.extensionPath, '.env')),
    (message) => logger.error(message),
    {
      read: () => context.globalState.get<Record<string, RetiredModel>>(RETIRED_MODELS_KEY) ?? {},
      remember: async (key, value) => {
        const current = context.globalState.get<Record<string, RetiredModel>>(RETIRED_MODELS_KEY) ?? {};
        await context.globalState.update(RETIRED_MODELS_KEY, { ...current, [key]: value });
      },
    }
  );
  const projects = new ProjectsPanel(context, service, logger, () => account.signOut());
  const account = new AccountPanel(
    context,
    {
      accounts,
      sso,
      logger,
      origin,
    },
    async () => {
      projects.open();
      account.close();
    }
  );
  const run = (action: () => Promise<void>) => async () => {
    try {
      await action();
    } catch (error) {
      logger.error('Argos: command failed');
      void vscode.window.showErrorMessage(
        error instanceof Error ? error.message : 'Error desconocido.'
      );
    }
  };
  const openPanel = vscode.commands.registerCommand(
    'argosAgents.openProjects',
    run(async () => {
      if (!(await accounts.hasSession(origin()))) {
        account.signIn();
        return;
      }
      projects.open();
    })
  );
  context.subscriptions.push(
    account,
    openPanel,
    createOpenPanelButton('argosAgents.openProjects'),
    registerActivityBarEntry('argosAgents.openProjects', logger),
    vscode.commands.registerCommand(
      'argosAgents.setProviderApiKey',
      run(async () => {
        const picked = await vscode.window.showQuickPick(
          apiKeyProviders().map((item) => ({
            label: item.label,
            providerKind: item.kind,
          })),
          { title: 'Proveedor de IA', ignoreFocusOut: true }
        );
        if (!picked) return;
        const apiKey = await vscode.window.showInputBox({
          title: `API key de ${picked.label}`,
          prompt: 'Se guardará en el almacén seguro de VS Code.',
          password: true,
          ignoreFocusOut: true,
        });
        if (!apiKey) return;
        await context.secrets.store(apiKeySecretName(picked.providerKind), apiKey);
        await projects.reloadModels();
        vscode.window.showInformationMessage(`API key de ${picked.label} guardada.`);
      })
    ),
    vscode.commands.registerCommand(
      'argosAgents.removeLocalProject',
      run(() => projects.removeLocalProject())
    ),
    vscode.commands.registerCommand(
      'argosAgents.changeResponseDirectory',
      run(async () => {
        const status = await service.status();
        if (status.kind !== 'installed')
          throw new Error('Instala un proyecto antes de configurar la carpeta.');
        const directory = await vscode.window.showInputBox({
          title: 'Carpeta para respuestas Markdown',
          prompt: 'Ruta relativa a la carpeta del proyecto.',
          value:
            status.manifest.response_output_dir ?? status.bundle.project.response_output_dir ?? '',
          validateInput: (value) => {
            try {
              return responseDirectory(value) ? undefined : 'Indica la carpeta de respuestas.';
            } catch (error) {
              return error instanceof Error ? error.message : 'Ruta no válida.';
            }
          },
        });
        if (directory !== undefined) await service.saveResponseDirectory(directory);
      })
    ),
    vscode.commands.registerCommand(
      'argosAgents.openSettings',
      run(async () => {
        await vscode.commands.executeCommand('workbench.action.openSettings', 'argosAgents');
      })
    ),
    vscode.commands.registerCommand(
      'argosAgents.login',
      run(() => account.signIn())
    ),
    vscode.commands.registerCommand(
      'argosAgents.activateAccount',
      run(() => account.activateAccount())
    ),
    vscode.commands.registerCommand(
      'argosAgents.changePassword',
      run(() => account.changePassword())
    ),
    vscode.commands.registerCommand(
      'argosAgents.logout',
      run(() => account.signOut())
    ),
    vscode.commands.registerCommand(
      'argosAgents.probeCopilot',
      run(async () => {
        const text = await new CopilotAdapter((message) =>
          logger.info(`Argos: ${message}`)
        ).probe();
        vscode.window.showInformationMessage(`Copilot respondió: ${text || '(vacío)'}`);
      })
    )
  );
  logger.info('Argos activated');
}
