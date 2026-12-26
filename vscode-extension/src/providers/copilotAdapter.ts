import * as vscode from 'vscode';
import type { BundleModel, ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';

/** GitHub Copilot through the VS Code language model API. It needs no API key from the bundle. */
export class CopilotAdapter implements ModelAdapter {
  readonly kinds = ['github_copilot'] as const;

  async chat({ system, messages, model }: ModelRequest): Promise<string> {
    const target = await selectCopilotModel(copilotModelId(model));
    if (!target)
      throw new Error(
        `El modelo ${model.name} de Copilot no está disponible en esta sesión de VS Code.`
      );
    const cancellation = new vscode.CancellationTokenSource();
    try {
      const response = await target.sendRequest(
        toCopilotMessages(system, messages),
        {},
        cancellation.token
      );
      let text = '';
      for await (const fragment of response.text) text += fragment;
      return text;
    } finally {
      cancellation.dispose();
    }
  }

  async listModels(): Promise<string[]> {
    const models = await vscode.lm.selectChatModels({ vendor: 'copilot' });
    return [...new Set(models.map((model) => model.id))].sort((a, b) => a.localeCompare(b));
  }
}

function copilotModelId(model: BundleModel): string {
  return model.model_identifier.replace(/^copilot\//, '');
}

/** Without a Copilot session no model is listed, so ask GitHub sign-in once and retry. */
async function selectCopilotModel(id: string): Promise<vscode.LanguageModelChat | undefined> {
  const find = async () => (await vscode.lm.selectChatModels({ vendor: 'copilot', id }))[0];
  const current = await find();
  if (current) return current;
  await vscode.authentication.getSession('github', ['user:email'], { createIfNone: true });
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
