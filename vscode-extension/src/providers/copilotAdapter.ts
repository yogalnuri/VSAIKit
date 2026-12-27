import * as vscode from 'vscode';
import type { BundleModel, ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';

/** GitHub Copilot through the VS Code language model API. It needs no API key from the bundle. */
export class CopilotAdapter implements ModelAdapter {
  readonly kinds = ['github_copilot'] as const;

  constructor(private readonly trace: (message: string) => void = () => undefined) {}

  async chat({ system, messages, model }: ModelRequest): Promise<string> {
    this.trace(`Copilot: iniciando llamada al modelo ${copilotModelId(model)}`);
    const target = await withCopilotStep(
      selectCopilotModel(copilotModelId(model)),
      'seleccionar el modelo de Copilot'
    );
    this.trace(`Copilot: modelo seleccionado: ${target ? target.id : 'ninguno'}`);
    if (!target)
      throw new Error(
        `El modelo ${model.name} de Copilot no está disponible en esta sesión de VS Code.`
      );
    const cancellation = new vscode.CancellationTokenSource();
    try {
      const response = await withCopilotStep(
        Promise.resolve(
          target.sendRequest(
            toCopilotMessages(system, messages),
            { modelOptions: { temperature: model.temperature, max_tokens: model.max_tokens } },
            cancellation.token
          )
        ),
        'enviar la petición a Copilot'
      );
      this.trace('Copilot: petición enviada, leyendo respuesta');
      let text = '';
      for await (const fragment of response.text) text += fragment;
      this.trace(`Copilot: respuesta recibida (${text.length} caracteres)`);
      return text;
    } finally {
      cancellation.cancel();
      cancellation.dispose();
    }
  }

  async listModels(): Promise<string[]> {
    await ensureCopilotSession();
    const models = await vscode.lm.selectChatModels({ vendor: 'copilot' });
    return [...new Set(models.map((model) => model.id))].sort((a, b) => a.localeCompare(b));
  }
}

function copilotModelId(model: BundleModel): string {
  return model.model_identifier.replace(/^copilot\//, '');
}

const COPILOT_STEP_TIMEOUT_MS = 30_000;

/** Names the Copilot step that stalled, so the user can tell which part of the call is stuck. */
function withCopilotStep<T>(promise: Promise<T>, step: string): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(
      () => reject(new Error(`Copilot no respondió al ${step} en 30 segundos.`)),
      COPILOT_STEP_TIMEOUT_MS
    );
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

/** Without a Copilot session no model is listed, so ask GitHub sign-in before listing or sending. */
async function ensureCopilotSession(): Promise<void> {
  await vscode.authentication.getSession('github', ['user:email'], { createIfNone: true });
}

async function selectCopilotModel(id: string): Promise<vscode.LanguageModelChat | undefined> {
  const find = async () => (await vscode.lm.selectChatModels({ vendor: 'copilot', id }))[0];
  const current = await find();
  if (current) return current;
  await ensureCopilotSession();
  return find();
}

function toCopilotMessages(
  system: string,
  messages: ChatMessage[]
): vscode.LanguageModelChatMessage[] {
  return [
    vscode.LanguageModelChatMessage.User(system),
    ...messages.map((message) =>
      message.role === 'assistant'
        ? vscode.LanguageModelChatMessage.Assistant(message.content)
        : vscode.LanguageModelChatMessage.User(message.content)
    ),
  ];
}
