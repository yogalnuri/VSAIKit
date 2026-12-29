import * as vscode from 'vscode';
import {
  CopilotClient,
  RuntimeConnection,
  type AssistantMessageEvent,
  type Model,
} from '@microsoft/copilot-sdk';
import type { BundleModel, ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';
import { copilotSessionOptions } from './copilotSessionOptions';

const COPILOT_CHAT_TIMEOUT_MS = 120_000;

/**
 * GitHub Copilot through the official Copilot SDK. The SDK runs the Copilot runtime as a child
 * process and authenticates with the GitHub session that VS Code already holds.
 */
export class CopilotAdapter implements ModelAdapter {
  readonly kinds = ['github_copilot', 'microsoft_copilot'] as const;

  constructor(private readonly trace: (message: string) => void = () => undefined) {}

  async chat({ system, messages, model, runtime }: ModelRequest): Promise<string> {
    const modelId = copilotModelId(model);
    this.trace(`Copilot: chat con ${modelId}`);
    return withCopilotClient(this.trace, async (client) => {
      const session = await client.createSession({
        model: modelId,
        systemMessage: { mode: 'replace', content: system },
        ...copilotSessionOptions(runtime),
      });
      try {
        const reply = await session.sendAndWait(
          { prompt: toPrompt(messages) },
          COPILOT_CHAT_TIMEOUT_MS
        );
        const text = assistantText(reply);
        if (!text) throw new Error('Copilot no devolvió texto.');
        this.trace(`Copilot: respuesta recibida (${text.length} caracteres)`);
        return text;
      } finally {
        await session.disconnect();
      }
    });
  }

  /** Diagnostic: one short prompt with the first model Copilot offers. */
  async probe(): Promise<string> {
    return withCopilotClient(this.trace, async (client) => {
      const [first] = await client.listModels();
      if (!first) throw new Error('Copilot no devuelve modelos en esta sesión.');
      this.trace(`Copilot probe: modelo ${first.id}`);
      const session = await client.createSession({
        model: first.id,
        systemMessage: { mode: 'replace', content: 'Responde en español.' },
        tools: { availableTools: [] },
      });
      try {
        return assistantText(
          await session.sendAndWait({ prompt: 'Responde solo con la palabra: ok' }, COPILOT_CHAT_TIMEOUT_MS)
        );
      } finally {
        await session.disconnect();
      }
    });
  }

  /** Called when the user approves the Copilot step: asks GitHub sign-in if needed and checks that Copilot offers models. */
  async verify(): Promise<void> {
    const models = await this.listModelIds();
    if (models.length === 0)
      throw new Error('GitHub Copilot no devuelve modelos. Revisa la suscripción y el inicio de sesión.');
  }

  async listModels(): Promise<string[]> {
    return this.listModelIds();
  }

  private listModelIds(): Promise<string[]> {
    return withCopilotClient(this.trace, async (client) => {
      const models = await client.listModels();
      return modelIds(models);
    });
  }
}

function copilotModelId(model: BundleModel): string {
  return model.model_identifier.replace(/^copilot\//, '');
}

function modelIds(models: readonly Model[]): string[] {
  return [...new Set(models.map((model) => model.id))].sort((a, b) => a.localeCompare(b));
}

/** Starts a Copilot client with the VS Code GitHub session and always stops it afterwards. */
async function withCopilotClient<T>(
  trace: (message: string) => void,
  use: (client: CopilotClient) => Promise<T>
): Promise<T> {
  const session = await vscode.authentication.getSession('github', ['user:email'], {
    createIfNone: true,
  });
  const client = new CopilotClient({
    mode: 'coding-agent',
    runtime: RuntimeConnection.forSpawnedStdio(),
    github: { token: session.accessToken },
  });
  try {
    await client.start();
    return await use(client);
  } finally {
    const errors = await client.stop();
    for (const error of errors) trace(`Copilot: error al cerrar: ${error.message}`);
  }
}

/** The SDK takes one prompt per turn, so earlier turns are sent as a transcript in the same prompt. */
function toPrompt(messages: ChatMessage[]): string {
  const current = messages[messages.length - 1]?.content ?? '';
  const history = messages.slice(0, -1);
  if (history.length === 0) return current;
  const transcript = history
    .map((message) => `${message.role === 'assistant' ? 'Asistente' : 'Usuario'}: ${message.content}`)
    .join('\n');
  return `Conversación previa:\n${transcript}\n\nMensaje actual del usuario:\n${current}`;
}

function assistantText(reply: AssistantMessageEvent | undefined): string {
  return reply?.data.content ?? '';
}
