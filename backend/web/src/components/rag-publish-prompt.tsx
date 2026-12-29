'use client';

import { useEffect, useState } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { useServices } from '@/components/services-context';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { message } from '@/application/configuration';
import type { Project } from '@/domain/projects';
import { DEFAULT_RAG_URL } from '@/domain/rag';


type Step = 'ask' | 'choose' | 'create';

export function RagPublishPrompt({ project, onClose, onAssigned }: {
  project: Project; onClose: () => void; onAssigned: () => void;
}) {
  const { configuration } = useServices();
  const rags = useResource({ kind: 'list', resource: 'rags' });
  const [step, setStep] = useState<Step>('ask');
  const [selectedId, setSelectedId] = useState('');
  const [name, setName] = useState('');
  const [baseUrl, setBaseUrl] = useState(DEFAULT_RAG_URL);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const assigned = Boolean(rags.data?.some((rag) => rag.project_ids.includes(project.id)));

  // Decide before showing: when the project already has a RAG, the prompt is skipped entirely.
  useEffect(() => {
    if (rags.data && assigned) onClose();
  }, [rags.data, assigned, onClose]);

  const currentId = selectedId || rags.data?.[0]?.id || '';

  async function assign(ragId: string) {
    await configuration.assignProjectRag(project.id, ragId);
    onAssigned();
    onClose();
  }

  async function run(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); }
    catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  if (!rags.data && !rags.error) return null;
  if (assigned) return null;

  // Stays open until the user answers: only the buttons close it, not Esc or clicks outside.
  return <Dialog open onOpenChange={() => undefined}>
    <DialogContent className="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>¿Quieres un RAG para {project.name}?</DialogTitle>
        <DialogDescription>Este proyecto todavía no tiene un RAG asignado. El RAG guarda los ficheros y las conversaciones como conocimiento del proyecto.</DialogDescription>
      </DialogHeader>
      <Notice error={error || rags.error} />
      {step === 'ask' && <div className="flex gap-2">
        <Button type="button" variant="outline" disabled={busy} onClick={onClose}>No, por ahora</Button>
        <Button type="button" disabled={busy || !rags.data} onClick={() => setStep(rags.data?.length ? 'choose' : 'create')}>Sí</Button>
      </div>}
      {step === 'choose' && <div className="space-y-3">
        <Field label="Definición de RAG existente">
          <select className={selectClass} value={currentId} disabled={busy}
            onChange={(e) => setSelectedId(e.target.value)}>
            {rags.data?.map((rag) => <option key={rag.id} value={rag.id}>{rag.name}</option>)}
          </select>
        </Field>
        <div className="flex flex-wrap gap-2">
          <Button type="button" disabled={busy || !currentId} onClick={() => run(() => assign(currentId))}>Usar este RAG</Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => setStep('create')}>Crear otro RAG</Button>
        </div>
      </div>}
      {step === 'create' && <form className="space-y-3" onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const created = await configuration.createRagDefinition({ name: name.trim(), description: '', base_url: baseUrl.trim() });
          await assign(created.id);
        });
      }}>
        <Field label="Nombre del RAG"><Input required maxLength={200} value={name} disabled={busy}
          onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="URL local del RAG"><Input required maxLength={500} value={baseUrl} disabled={busy}
          onChange={(e) => setBaseUrl(e.target.value)} /></Field>
        <div className="flex gap-2">
          <Button type="submit" disabled={busy}>Crear y asignar</Button>
          {rags.data?.length ? <Button type="button" variant="outline" disabled={busy} onClick={() => setStep('choose')}>Volver</Button> : null}
        </div>
      </form>}
    </DialogContent>
  </Dialog>;
}
