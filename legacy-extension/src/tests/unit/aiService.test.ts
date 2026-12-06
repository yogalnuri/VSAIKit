/**
 * AI Service Tests
 *
 * Tests for the AI Service business logic layer.
 */

import * as assert from 'assert';
import { AIService } from '@application/services/aiService';
import { AIProviderFactory } from '@infrastructure/ai/providerFactory';
import { IAIProvider, IExtensionConfig } from '@shared/types';
import { AI_PROVIDERS } from '@shared/constants';
import { ExtensionLogger } from '@infrastructure/logger';

suite('AI Service Tests', () => {
  let aiService: AIService;

  setup(() => {
    aiService = new AIService(AIProviderFactory.getInstance(), ExtensionLogger.getInstance());
  });

  test('Should use the injected provider factory', async () => {
    const config: IExtensionConfig = { aiProvider: 'custom' };
    const provider: IAIProvider = {
      name: 'Custom provider',
      isConfigured: async () => true,
      testConnection: async () => true,
      generateCompletion: async (prompt) => `Custom: ${prompt}`,
      streamCompletion: async function* (prompt) {
        yield prompt;
      },
    };
    let receivedConfig: IExtensionConfig | undefined;
    const messages: string[] = [];
    const service = new AIService(
      {
        createProvider: (value) => {
          receivedConfig = value;
          return provider;
        },
      },
      {
        info: (message) => messages.push(message),
        debug: (message) => messages.push(message),
        error: (message) => messages.push(message),
      }
    );

    await service.initialize(config);

    assert.strictEqual(receivedConfig, config);
    assert.strictEqual(service.getProviderName(), 'Custom provider');
    assert.strictEqual(await service.getCompletion('test'), 'Custom: test');
    assert.deepStrictEqual(messages, [
      'AI Service initialized successfully',
      'Completion generated',
    ]);
  });

  test('Should initialize with mock provider', async () => {
    const config: IExtensionConfig = {
      aiProvider: AI_PROVIDERS.MOCK,
    };

    await aiService.initialize(config);
    assert.ok(aiService.isReady());
  });

  test('Should generate completion', async () => {
    const config: IExtensionConfig = {
      aiProvider: AI_PROVIDERS.MOCK,
    };

    await aiService.initialize(config);
    const result = await aiService.getCompletion('test prompt');
    assert.ok(result);
    assert.ok(result.includes('test prompt'));
  });

  test('Should stream completion', async () => {
    const config: IExtensionConfig = {
      aiProvider: AI_PROVIDERS.MOCK,
    };

    await aiService.initialize(config);

    let result = '';
    for await (const chunk of aiService.streamCompletion('test')) {
      result += chunk;
    }

    assert.ok(result.length > 0);
  });
});
