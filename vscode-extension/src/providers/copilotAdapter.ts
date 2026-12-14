import * as vscode from 'vscode';
import type { BundleModel, ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';

/** GitHub Copilot through the VS Code language model API. It needs no API key from the bundle. */
export class CopilotAdapter implements ModelAdapter {
  readonly kinds = ['copilot'] as const;

  async chat({ system, messages, model }: ModelRequest): Promise<string> {
    const selected = await vscode.lm.selectChatModels({
      vendor: 'copilot',
      id: copilotModelId(model),
    });
    const target = selected[0];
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
}

function copilotModelId(model: BundleModel): string {
  return model.model_identifier.replace(/^copilot\//, '');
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
