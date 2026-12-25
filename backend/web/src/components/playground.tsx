'use client';

import { useServices } from '@/components/services-context';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { PlaygroundOutput } from '@/components/playground-output';
import { record, text, type WorkflowEvent } from '@/application/playground';

type View = {
  id: string; status: string; events: WorkflowEvent[]; role: string;
  architect: unknown; developer: unknown; route: unknown; knowledge: unknown;
  tokens: number; cost: number;
};
const empty: View = { id: '', status: 'idle', events: [], role: '', architect: null, developer: null, route: null, knowledge: null, tokens: 0, cost: 0 };

function applyEvent(view: View, event: WorkflowEvent): View {
  const next = { ...view, id: event.execution_id || view.id, events: [...view.events, event] };
  if (typeof event.total_tokens === 'number') next.tokens = event.total_tokens;
  if (typeof event.total_cost === 'number') next.cost = event.total_cost;
  if (event.event === 'approval_required') {
    next.status = 'waiting_approval';
    next.role = event.role || '';
    if (event.architect_proposal != null) next.architect = event.architect_proposal;
  } else if (event.event === 'workflow_completed') {
    next.status = 'completed';
    const output = record(event.output);
    if (output) {
      next.architect = output.architect_proposal;
      next.developer = output.developer_proposal;
      next.route = output.route_decision;
      next.knowledge = output.knowledge_summary;
    }
  } else if (event.event === 'error') next.status = 'failed';
  else if (event.event === 'node_completed') {
    if (event.node === 'router') next.route = event.output;
    if (event.node === 'knowledge') next.knowledge = event.output;
    if (event.node === 'architect') next.architect = event.output;
    if (event.node === 'developer') next.developer = event.output;
  }
  return next;
}

export function Playground() {
  const { playground } = useServices();
  const [ticket, setTicket] = useState('');
  const [feedback, setFeedback] = useState('');
  const [view, setView] = useState<View>(empty);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [lookup, setLookup] = useState('');
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const id = useRef('');
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; controller.current?.abort(); };
  }, []);

  async function restore(executionId: string, signal?: AbortSignal) {
    const execution = await playground.getExecution(executionId, signal);
    if (!mounted.current || signal?.aborted) return;
    const state = record(execution.final_output_json?.workflow_state);
    const events = (Array.isArray(execution.trace_json) ? execution.trace_json : [])
      .filter((entry): entry is WorkflowEvent => typeof record(entry)?.event === 'string');
    id.current = execution.id;
    setLookup(execution.id);
    setView({
      id: execution.id, status: execution.status, events, role: text(state?.pending_role),
      architect: state?.architect_proposal, developer: state?.developer_proposal,
      route: state?.route_decision, knowledge: state?.knowledge_summary,
      tokens: execution.total_tokens, cost: execution.estimated_cost_usd,
    });
  }

  async function run(executionId: string | null, body: unknown, fresh: boolean) {
    if (controller.current) return;
    const abort = new AbortController();
    controller.current = abort;
    setBusy(true);
    setError('');
    if (fresh) { id.current = ''; setLookup(''); setView({ ...empty, status: 'running' }); }
    else setView((previous) => ({ ...previous, status: 'running' }));
    try {
      const onEvent = (event: WorkflowEvent) => {
        if (!mounted.current) return;
        if (event.execution_id) { id.current = event.execution_id; setLookup(event.execution_id); }
        setView((previous) => applyEvent(previous, event));
        if (event.event === 'error') setError(event.message || 'El flujo ha fallado.');
      };
      if (executionId === null) await playground.start(body, abort.signal, onEvent);
      else await playground.approve(executionId, body, abort.signal, onEvent);
    } catch (reason) {
      if (!mounted.current) return;
      setError(abort.signal.aborted
        ? 'Conexión interrumpida. Consulta el estado persistido antes de continuar.'
        : reason instanceof Error ? reason.message : 'Error de conexión.');
      setView((previous) => ({ ...previous, status: 'disconnected' }));
      if (id.current) {
        try { await restore(id.current); }
        catch {
          if (mounted.current) setError((previous) => `${previous} No se pudo consultar el estado; inténtalo de nuevo.`);
        }
      }
    } finally {
      if (controller.current === abort) controller.current = null;
      if (mounted.current) setBusy(false);
    }
  }

  async function refresh() {
    if (controller.current || !lookup.trim()) return;
    const abort = new AbortController();
    controller.current = abort;
    setBusy(true); setError('');
    try { await restore(lookup.trim(), abort.signal); }
    catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : 'No se pudo consultar la ejecución.');
    } finally {
      if (controller.current === abort) controller.current = null;
      if (mounted.current) setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ticket.trim()) return;
    void run(null, { ticket_text: ticket, workflow_type: 'auto', workspace_context: {} }, true);
  }

  return <div className="space-y-6">
    <form onSubmit={submit} className="space-y-2">
      <label htmlFor="playground-ticket" className="block font-medium">Ticket o incidencia</label>
      <textarea id="playground-ticket" required maxLength={50000} value={ticket} onChange={(e) => setTicket(e.target.value)}
        className="min-h-32 w-full rounded border p-2" disabled={busy} />
      <button className="rounded bg-indigo-700 px-4 py-2 text-white disabled:opacity-50" disabled={busy || !ticket.trim()}>Iniciar ejecución</button>
      {busy && <button type="button" className="ml-2 rounded border px-4 py-2" onClick={() => controller.current?.abort()}>Desconectar</button>}
    </form>
    <div className="space-y-2">
      <label htmlFor="playground-id" className="block font-medium">Consultar ejecución por ID</label>
      <input id="playground-id" value={lookup} onChange={(e) => setLookup(e.target.value)} className="w-full rounded border p-2" />
      <button type="button" disabled={busy || !lookup.trim()} onClick={() => void refresh()} className="rounded border px-4 py-2 disabled:opacity-50">Consultar estado</button>
    </div>
    {error && <p role="alert" className="rounded bg-red-50 p-3 text-red-800">{error}</p>}
    {view.id && <p className="break-all">Ejecución: {view.id} · Estado: {view.status} · Tokens: {view.tokens} · Coste: ${view.cost.toFixed(6)}</p>}
    <section aria-live="polite">
      <h2 className="text-lg font-semibold">Timeline</h2>
      <ol className="list-inside list-decimal space-y-1">
        {view.events.map((event, index) => <li key={index}>{event.event}{event.node ? ` · ${event.node}` : ''}{event.role ? ` · ${event.role}` : ''}{event.tool ? ` · ${event.tool}` : ''}</li>)}
      </ol>
    </section>
    {view.status === 'waiting_approval' && <section className="space-y-2 rounded border p-4">
      <h2 className="font-semibold">Aprobación requerida: {view.role || 'agente'}</h2>
      <label htmlFor="playground-feedback" className="block">Feedback (opcional)</label>
      <textarea id="playground-feedback" maxLength={10000} value={feedback} onChange={(e) => setFeedback(e.target.value)} className="w-full rounded border p-2" />
      <div className="flex gap-2">
        {[true, false].map((approved) => <button key={String(approved)} type="button" disabled={busy || !view.id}
          className="rounded border px-4 py-2 disabled:opacity-50"
          onClick={() => void run(view.id, { approved, feedback: feedback || null }, false)}>
          {approved ? 'Aprobar' : 'Rechazar'}
        </button>)}
      </div>
      <p className="text-sm">El rechazo puede detener el flujo o solicitar una nueva propuesta, según el agente.</p>
    </section>}
    <PlaygroundOutput architect={view.architect} developer={view.developer} route={view.route} knowledge={view.knowledge} />
  </div>;
}
