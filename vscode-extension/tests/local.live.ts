import { strict as assert } from 'node:assert';
import { LocalGenkitProvider } from '../src/providers/localGenkitProvider';

async function main(): Promise<void> {
  const model = process.env.TFM_OLLAMA_MODEL;
  const origin = process.env.TFM_OLLAMA_URL;
  if (!model || !origin) throw new Error('Configura TFM_OLLAMA_MODEL y TFM_OLLAMA_URL para la prueba local.');
  const events: string[] = [];
  const provider = new LocalGenkitProvider(model, origin);
  await provider.start('Analiza el fragmento sintético y explica brevemente su comportamiento. No propongas parches.', {
    workspace: 'synthetic', active_file: 'sample.py', file_content: 'def add(a, b):\n    return a + b\n',
    selection: 'return a + b', diagnostics: [], git_diff: '', warnings: [],
  }, async (event) => { events.push(event.event); });
  assert.deepEqual(events, ['node_started', 'node_completed', 'workflow_completed']);
  console.log('Prueba real de Genkit y Ollama completada con datos sintéticos.');
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : 'Error desconocido.');
  process.exitCode = 1;
});
