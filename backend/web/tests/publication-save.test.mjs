import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import typescript from 'typescript';

function adapter(kind, responses) {
  const calls = [];
  const modules = new Map();
  function load(url) {
    if (modules.has(url.href)) return modules.get(url.href);
    const exports = {};
    modules.set(url.href, exports);
    runInNewContext(typescript.transpileModule(readFileSync(url, 'utf8'), {
      compilerOptions: { module: typescript.ModuleKind.CommonJS, target: typescript.ScriptTarget.ES2022 },
    }).outputText, {
      exports, Error, FormData,
      window: { location: { replace: () => {} } },
      fetch: async (path, options) => {
        calls.push({ path, method: options.method, body: JSON.parse(options.body) });
        const next = responses.shift();
        if (next instanceof Error) throw next;
        assert.ok(next, 'Unexpected request');
        return { ok: next.status < 400, status: next.status, json: async () => ({ detail: next.detail }) };
      },
      require: (name) => load(name.startsWith('@/')
        ? new URL(`../src/${name.slice(2)}.ts`, import.meta.url)
        : new URL(`${name}.ts`, url)),
    });
    return exports;
  }
  const repository = load(new URL(`../src/infrastructure/${kind}-repository.ts`, import.meta.url))[`${kind}Repository`];
  const { DraftSavedError } = load(new URL('../src/application/publication-save.ts', import.meta.url));
  return { repository, calls, DraftSavedError };
}

for (const kind of ['project', 'agent', 'skill', 'prompt']) {
  for (const id of [undefined, 'existing']) {
    test(`${kind} ${id ? 'update' : 'creation'} preserves rejected publication as a draft`, async () => {
      const { repository, calls, DraftSavedError } = adapter(kind, [
        { status: 422, detail: 'Completa la configuración.' }, { status: 200 },
      ]);
      const changes = { name: 'Example', is_draft: false, expected_draft_revision: 3, agent_sections: { objective: 'Keep me' } };
      await assert.rejects(repository.save(id, changes), (error) =>
        error instanceof DraftSavedError && /Guardado como borrador.*Completa la configuración/.test(error.message));
      assert.equal(calls.length, 2);
      assert.equal(calls[0].path, `/api/backend/${kind}s${id ? '/existing' : ''}`);
      assert.equal(calls[1].path, calls[0].path);
      assert.equal(calls[1].method, id ? kind === 'project' ? 'PUT' : 'PATCH' : 'POST');
      assert.deepEqual(calls[1].body, { ...changes, is_draft: true });
    });
  }
}

test('successful publications are not saved again as drafts', async () => {
  const { repository, calls } = adapter('project', [{ status: 200 }]);
  await repository.save('existing', { is_draft: false });
  assert.equal(calls.length, 1);
});

for (const status of [401, 403, 404, 409, 500]) {
  test(`HTTP ${status} does not trigger a fallback write`, async () => {
    const { repository, calls, DraftSavedError } = adapter('project', [{ status, detail: 'Failed' }]);
    await assert.rejects(repository.save('existing', { is_draft: false }), (error) =>
      error instanceof Error && !(error instanceof DraftSavedError));
    assert.equal(calls.length, 1);
  });
}

test('connection failure does not trigger a fallback write', async () => {
  const { repository, calls } = adapter('project', [new Error('Offline')]);
  await assert.rejects(repository.save(null, { is_draft: false }), /Offline/);
  assert.equal(calls.length, 1);
});

test('failed draft persistence is not reported as saved', async () => {
  const { repository, calls, DraftSavedError } = adapter('project', [
    { status: 422, detail: 'Invalid hierarchy' }, { status: 409, detail: 'Stale revision' },
  ]);
  await assert.rejects(repository.save('existing', { is_draft: false }), (error) =>
    !(error instanceof DraftSavedError) &&
    /No se pudo guardar el borrador: Stale revision/.test(error.message));
  assert.equal(calls.length, 2);
});

test('an invalid explicit draft is not retried or reported as saved', async () => {
  const { repository, calls, DraftSavedError } = adapter('project', [{ status: 422, detail: 'Invalid data' }]);
  await assert.rejects(repository.save(null, { is_draft: true }), (error) => !(error instanceof DraftSavedError));
  assert.equal(calls.length, 1);
});
