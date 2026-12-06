import type { PlaygroundPort } from '@/application/playground';
import { getExecution, getAllExecutions, postStream } from './playground-api';

export const playgroundHttp: PlaygroundPort = {
  getExecution, getAllExecutions,
  start: (body, signal, onEvent) => postStream('/stream', body, signal, onEvent),
  approve: (id, body, signal, onEvent) => postStream(`/${encodeURIComponent(id)}/approve`, body, signal, onEvent),
};

