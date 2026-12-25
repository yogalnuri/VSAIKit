'use client';

import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { SerwistProvider } from '@serwist/turbopack/react';
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import type { ExecutionOptions, WorkflowEvent } from '@/domain/types';
import type { MobileControlPlane } from '@/application/control-plane';

type StreamState = {
  busy: boolean;
  executionId: string | null;
  events: WorkflowEvent[];
  error: string | null;
  start: (ticket: string, options: ExecutionOptions, onStarted: (id: string) => void) => Promise<void>;
  approve: (id: string, approved: boolean, feedback: string) => Promise<void>;
  observe: (id: string, after: number) => Promise<void>;
};

const StreamContext = createContext<StreamState | null>(null);
const ControlPlaneContext = createContext<MobileControlPlane | null>(null);

function StreamProvider({ children }: Readonly<{ children: React.ReactNode }>) {
  const query = useQueryClient();
  const controlPlane = useControlPlane();
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const [executionId, setExecutionId] = useState<string | null>(null);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    void query.invalidateQueries({ queryKey: ['executions'] });
    void query.invalidateQueries({ queryKey: ['execution'] });
  }, [query]);

  const receive = useCallback((event: WorkflowEvent) => {
    if (event.event === 'stream_reconnecting') {
      setError(event.message || 'Reconectando…');
      return;
    }
    setError(event.event === 'error' ? event.message || 'El flujo ha fallado.' : null);
    setEvents((previous) => [...previous, event]);
  }, []);

  const start = useCallback(async (ticket: string, options: ExecutionOptions, onStarted: (id: string) => void) => {
    if (running.current) throw new Error('Ya hay una ejecución en curso.');
    running.current = true;
    setBusy(true); setError(null); setEvents([]); setExecutionId(null);
    try {
      await controlPlane.start(ticket, options, (event) => {
        receive(event);
        if (event.event === 'execution_started' && event.execution_id) {
          setExecutionId(event.execution_id);
          onStarted(event.execution_id);
        }
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Error de ejecución.');
    } finally { running.current = false; setBusy(false); refresh(); }
  }, [controlPlane, receive, refresh]);

  const approve = useCallback(async (id: string, approved: boolean, feedback: string) => {
    if (running.current) throw new Error('Ya hay una ejecución en curso.');
    running.current = true;
    setBusy(true); setError(null); setExecutionId(id); setEvents([]);
    try {
      await controlPlane.approve(id, approved, feedback, (event) => {
        receive(event);
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Error de aprobación.');
      throw reason;
    } finally { running.current = false; setBusy(false); refresh(); }
  }, [controlPlane, receive, refresh]);

  const observe = useCallback(async (id: string, after: number) => {
    if (running.current) return;
    running.current = true;
    setBusy(true); setError(null); setExecutionId(id); setEvents([]);
    try {
      const current = await controlPlane.execution(id);
      query.setQueryData(['execution', id], current);
      if (current.status === 'running') {
        await controlPlane.observe(id, Math.max(after, current.trace_json.length), receive);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Error de seguimiento.');
    } finally { running.current = false; setBusy(false); refresh(); }
  }, [controlPlane, query, receive, refresh]);

  const value = useMemo(() => ({ busy, executionId, events, error, start, approve, observe }),
    [busy, executionId, events, error, start, approve, observe]);
  return <StreamContext.Provider value={value}>{children}</StreamContext.Provider>;
}

export function Providers({ children, controlPlane }: Readonly<{ children: React.ReactNode; controlPlane: MobileControlPlane }>) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true }, mutations: { retry: false } },
  }));
  return <SerwistProvider swUrl="/serwist/sw.js" options={{ scope: '/' }} cacheOnNavigation={false} reloadOnOnline={false}>
    <ControlPlaneContext.Provider value={controlPlane}>
      <QueryClientProvider client={client}><StreamProvider>{children}</StreamProvider></QueryClientProvider>
    </ControlPlaneContext.Provider>
  </SerwistProvider>;
}

export function useControlPlane() {
  const value = useContext(ControlPlaneContext);
  if (!value) throw new Error('ControlPlaneProvider no disponible.');
  return value;
}

export function useStream() {
  const value = useContext(StreamContext);
  if (!value) throw new Error('StreamProvider no disponible.');
  return value;
}
