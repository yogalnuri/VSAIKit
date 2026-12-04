'use client';

import * as Dialog from '@radix-ui/react-dialog';
import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { record } from '@/domain/types';
import { Diagram } from './diagram';
import { useControlPlane, useStream } from './providers';
import { Shell } from './shell';

function text(value: unknown): string { return typeof value === 'string' ? value : ''; }
function scalar(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean' ? String(value) : '';
}

function keyed<T>(items: T[]): { key: string; value: T }[] {
  const counts = new Map<string, number>();
  return items.map((value) => {
    const identity = JSON.stringify(value) ?? 'null';
    const occurrence = counts.get(identity) ?? 0;
    counts.set(identity, occurrence + 1);
    return { key: `${identity}:${occurrence}`, value };
  });
}

function Proposal({ architect, developer }: Readonly<{ architect: unknown; developer: unknown }>) {
  const design = record(architect);
  const code = record(developer);
  const tasks = Array.isArray(design?.tasks) ? design.tasks : [];
  const patches = Array.isArray(code?.file_patches) ? code.file_patches : [];
  const [copied, setCopied] = useState('');
  const [copyError, setCopyError] = useState('');
  return <>
    {design && <section className="card space-y-3">
      <h2 className="text-lg font-semibold">Diseño técnico</h2>
      <p className="whitespace-pre-wrap break-words">{text(design.summary)}</p>
      {text(design.mermaid_diagram) && <Diagram source={text(design.mermaid_diagram)} />}
      {keyed(tasks).map(({ key, value: task }) => {
        const item = record(task);
        return <article className="rounded-xl bg-slate-800 p-3" key={key}>
          <strong>{text(item?.title)}</strong>
          <p>Horas: {scalar(item?.hours_min)}–{scalar(item?.hours_max)} · Riesgo: {text(item?.risk)}</p>
        </article>;
      })}
    </section>}
    {code && <section className="card space-y-3">
      <h2 className="text-lg font-semibold">Parches propuestos</h2>
      <p className="whitespace-pre-wrap">{text(code.explanation)}</p>
      {keyed(patches).map(({ key, value: patch }) => {
        const item = record(patch);
        const removed = text(item?.search_block).split('\n').map((line) => `- ${line}`).join('\n');
        const added = text(item?.replace_block).split('\n').map((line) => `+ ${line}`).join('\n');
        const diff = `--- ${text(item?.file_path)}\n+++ ${text(item?.file_path)}\n${removed}\n${added}`;
        return <article key={key} className="space-y-2">
          <h3 className="break-all font-semibold">{text(item?.file_path)}</h3>
          <pre className="max-h-80 overflow-auto rounded bg-slate-950 p-3 text-xs">{diff}</pre>
          <button className="button-secondary" onClick={() => {
            void navigator.clipboard.writeText(diff).then(() => { setCopied(text(item?.file_path)); setCopyError(''); })
              .catch(() => setCopyError('No se pudo copiar. Comprueba los permisos del navegador.'));
          }}>Copiar parche</button>
        </article>;
      })}
      {copied && <output>Copiado: {copied}</output>}
      {copyError && <p role="alert">{copyError}</p>}
    </section>}
  </>;
}

export function ExecutionDetail({ id }: Readonly<{ id: string }>) {
  const controlPlane = useControlPlane();
  const execution = useQuery({ queryKey: ['execution', id], queryFn: () => controlPlane.execution(id), refetchInterval: 10000 });
  const stream = useStream();
  const { refetch } = execution;
  const [feedback, setFeedback] = useState('');
  const [open, setOpen] = useState(false);
  const [actionError, setActionError] = useState('');
  const observedCursor = useRef('');
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === 'visible') void refetch(); };
    document.addEventListener('visibilitychange', refresh);
    return () => document.removeEventListener('visibilitychange', refresh);
  }, [refetch]);
  const { busy, executionId, error, observe } = stream;
  const status = execution.data?.status;
  const traceLength = execution.data?.trace_json.length ?? 0;
  useEffect(() => {
    const key = `${id}:${traceLength}`;
    if (status === 'running' && !busy && (executionId !== id || !error) && observedCursor.current !== key) {
      observedCursor.current = key;
      void observe(id, traceLength);
    }
  }, [id, status, traceLength, busy, executionId, error, observe]);
  const active = stream.executionId === id;
  const persistedEvents = (execution.data?.trace_json ?? []).map(record).filter((value) => value !== null);
  const events = active && stream.busy
    ? [...persistedEvents, ...stream.events.filter((event) => event.cursor === undefined || event.cursor > persistedEvents.length)]
    : persistedEvents;
  const snapshot = record(execution.data?.final_output_json?.workflow_state);
  const architectEvent = [...events].reverse().find((event) => event.event === 'approval_required' || (event.event === 'node_completed' && event.node === 'architect'));
  const developerEvent = [...events].reverse().find((event) => event.event === 'node_completed' && event.node === 'developer');
  const architect = architectEvent?.architect_proposal ?? architectEvent?.output ?? snapshot?.architect_proposal;
  const developer = developerEvent?.output ?? snapshot?.developer_proposal;
  async function approve(approved: boolean) {
    setActionError('');
    try { await stream.approve(id, approved, approved ? '' : feedback); setOpen(false); setFeedback(''); }
    catch (error) { setActionError(error instanceof Error ? error.message : 'No se pudo continuar.'); }
  }
  return <Shell title="Ejecución">
    {execution.isPending && <output>Cargando ejecución…</output>}
    {execution.error && <p role="alert">{execution.error.message}</p>}
    {execution.data && <>
      <section className="card space-y-2">
        <h2 className="break-words font-semibold">{execution.data.input_ticket}</h2>
        <p>Estado: {stream.busy && active ? 'en curso' : execution.data.status}</p>
        <p className="text-sm">{execution.data.total_tokens} tokens · ${execution.data.estimated_cost_usd.toFixed(4)}</p>
      </section>
      {active && stream.error && <p role="alert" className="text-red-300">{stream.error}</p>}
      <section className="card space-y-2"><h2 className="font-semibold">Timeline</h2>
        {events.length === 0 && <p>Sin eventos todavía.</p>}
        {keyed(events).map(({ key, value: event }) => <details className="rounded-xl bg-slate-800 p-3" key={key}>
          <summary className="min-h-11 cursor-pointer">{scalar(event.node) || scalar(event.role) || 'Flujo'} · {scalar(event.event)}</summary>
          {typeof event.tool === 'string' && <p>Herramienta: {event.tool}</p>}
          {typeof event.message === 'string' && <p>{event.message}</p>}
        </details>)}
      </section>
      <Proposal architect={architect} developer={developer} />
      {actionError && <p role="alert" className="text-red-300">{actionError}</p>}
      {execution.data.status === 'waiting_approval' && !(stream.busy && active) && <div className="sticky bottom-20 z-10 grid grid-cols-2 gap-2 rounded-xl bg-slate-900 p-2 shadow-lg">
        <button className="button" onClick={() => void approve(true)}>Aprobar y continuar</button>
        <Dialog.Root open={open} onOpenChange={setOpen}>
          <Dialog.Trigger className="button-secondary">Solicitar cambios</Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-30 bg-black/70" />
            <Dialog.Content className="fixed inset-x-0 bottom-0 z-40 mx-auto max-w-2xl rounded-t-2xl border border-slate-700 bg-slate-900 p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))]">
              <Dialog.Title className="text-lg font-bold">Solicitar cambios</Dialog.Title>
              <Dialog.Description className="my-2 text-sm text-slate-300">Describe qué debe cambiar el agente.</Dialog.Description>
              <label className="field">Feedback<textarea rows={4} maxLength={10000} value={feedback} onChange={(event) => setFeedback(event.target.value)} /></label>
              {actionError && <p role="alert" className="text-red-300">{actionError}</p>}
              <div className="mt-4 flex gap-2"><button className="button flex-1" disabled={!feedback.trim() || stream.busy} onClick={() => void approve(false)}>Enviar</button><Dialog.Close className="button-secondary">Cancelar</Dialog.Close></div>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      </div>}
    </>}
  </Shell>;
}
