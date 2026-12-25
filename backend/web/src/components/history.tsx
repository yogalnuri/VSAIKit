'use client';

import { useServices } from '@/components/services-context';

import { useEffect, useRef, useState } from 'react';
import { PlaygroundOutput } from '@/components/playground-output';
import { historyMetrics, record, text, type Execution } from '@/application/playground';

export function History() {
  const { playground } = useServices();
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [detail, setDetail] = useState<Execution | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const detailRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    const abort = new AbortController();
    playground.getAllExecutions(abort.signal).then((result) => {
      if (!abort.signal.aborted) { setExecutions(result); setLoaded(true); }
    }).catch((reason: unknown) => {
      if (!abort.signal.aborted) setError(reason instanceof Error ? reason.message : 'No se pudo cargar el historial.');
    }).finally(() => {
      if (!abort.signal.aborted) setLoading(false);
    });
    return () => { abort.abort(); detailRequest.current?.abort(); };
  }, [playground]);

  async function showDetail(id: string) {
    detailRequest.current?.abort();
    const abort = new AbortController();
    detailRequest.current = abort;
    setDetail(null); setDetailLoading(true); setError('');
    try {
      const result = await playground.getExecution(id, abort.signal);
      if (!abort.signal.aborted) setDetail(result);
    } catch (reason) {
      if (!abort.signal.aborted) setError(reason instanceof Error ? reason.message : 'No se pudo cargar el detalle.');
    } finally {
      if (!abort.signal.aborted) setDetailLoading(false);
    }
  }

  const metrics = historyMetrics(executions);
  const state = record(detail?.final_output_json?.workflow_state);
  return <div className="space-y-6">
    {loading && <p>Cargando historial…</p>}
    {error && <p role="alert" className="rounded bg-red-50 p-3 text-red-800">{error}</p>}
    {!loading && loaded && <>
      <div className="grid gap-3 sm:grid-cols-3">
        <p className="rounded border p-3">Ejecuciones: <strong>{metrics.count}</strong></p>
        <p className="rounded border p-3">Tokens: <strong>{metrics.tokens}</strong></p>
        <p className="rounded border p-3">Coste acumulado: <strong>${metrics.cost.toFixed(6)}</strong></p>
      </div>
      <section>
        <h2 className="text-lg font-semibold">Latencia media por modelo</h2>
        <p className="text-sm">Duración de llamadas LLM con muestras disponibles; no incluye ejecuciones antiguas sin métricas.</p>
        {metrics.latencies.length === 0 ? <p>Sin muestras de latencia por modelo.</p> :
          <div className="overflow-x-auto"><table className="w-full text-left text-sm">
            <thead><tr><th>Modelo</th><th>ID</th><th>Muestras</th><th>Media (ms)</th></tr></thead>
            <tbody>{metrics.latencies.map((model) => <tr key={model.id}><td>{model.name}</td><td>{model.id}</td><td>{model.count}</td><td>{model.averageMs.toFixed(1)}</td></tr>)}</tbody>
          </table></div>}
      </section>
      <section>
        <h2 className="text-lg font-semibold">Ejecuciones</h2>
        {executions.length === 0 ? <p>No hay ejecuciones.</p> : <div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <thead><tr><th>Fecha</th><th>Ticket</th><th>Estado</th><th>Tokens</th><th>Coste USD</th><th>Detalle</th></tr></thead>
          <tbody>{executions.map((execution) => <tr key={execution.id}>
            <td>{new Date(execution.created_at).toLocaleString()}</td>
            <td className="max-w-80 truncate">{execution.input_ticket}</td><td>{execution.status}</td>
            <td>{execution.total_tokens}</td><td>{execution.estimated_cost_usd.toFixed(6)}</td>
            <td><button className="underline" onClick={() => void showDetail(execution.id)}>Ver</button></td>
          </tr>)}</tbody>
        </table></div>}
      </section>
    </>}
    {detailLoading && <p>Cargando detalle…</p>}
    {detail && <section className="space-y-4 rounded border p-4">
      <h2 className="break-all text-lg font-semibold">Ejecución {detail.id}</h2>
      <p className="whitespace-pre-wrap">{detail.input_ticket}</p>
      <p>Estado: {detail.status}{text(state?.pending_role) ? ` · Aprobación pendiente: ${text(state?.pending_role)}` : ''}</p>
      <details><summary>Traza</summary><pre className="max-h-96 overflow-auto whitespace-pre-wrap">{JSON.stringify(detail.trace_json, null, 2)}</pre></details>
      <PlaygroundOutput architect={state?.architect_proposal} developer={state?.developer_proposal}
        route={state?.route_decision} knowledge={state?.knowledge_summary} />
    </section>}
  </div>;
}
