import { record } from './types';

export interface WorkflowTransition {
  target_step_id: string;
  condition: string;
}

export interface WorkflowStep {
  id: string;
  name: string;
  instructions: string;
  agent_ids: string[];
  transitions: WorkflowTransition[];
}

export interface ProjectWorkflow {
  id: string;
  project_id: string;
  name: string;
  version: number;
  router_agent_id: string;
  initial_step_id: string;
  steps: WorkflowStep[];
}

const INVALID = 'El backend devolvió una definición de flujo no válida.';

function text(value: Record<string, unknown> | null, key: string, allowEmpty = false): string {
  const result = value?.[key];
  if (typeof result !== 'string' || (!allowEmpty && !result.trim())) throw new Error(INVALID);
  return result;
}

function array<T>(value: unknown, parse: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new Error(INVALID);
  return value.map(parse);
}

function transition(value: unknown): WorkflowTransition {
  const item = record(value);
  return { target_step_id: text(item, 'target_step_id'), condition: text(item, 'condition') };
}

function step(value: unknown): WorkflowStep {
  const item = record(value);
  const agentIds = array(item?.agent_ids, (id) => {
    if (typeof id !== 'string' || !id.trim()) throw new Error(INVALID);
    return id;
  });
  if (!agentIds.length || new Set(agentIds).size !== agentIds.length) throw new Error(INVALID);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    instructions: text(item, 'instructions', true),
    agent_ids: agentIds,
    transitions: array(item?.transitions, transition),
  };
}

function workflow(value: unknown): ProjectWorkflow {
  const item = record(value);
  const version = item?.version;
  if (typeof version !== 'number' || !Number.isSafeInteger(version) || version < 1)
    throw new Error(INVALID);
  const steps = array(item?.steps, step);
  const ids = new Set(steps.map((entry) => entry.id));
  const initial = text(item, 'initial_step_id');
  if (
    !steps.length ||
    ids.size !== steps.length ||
    !ids.has(initial) ||
    steps.some((entry) => entry.transitions.some((target) => !ids.has(target.target_step_id)))
  )
    throw new Error(INVALID);
  return {
    id: text(item, 'id'),
    project_id: text(item, 'project_id'),
    name: text(item, 'name'),
    version,
    router_agent_id: text(item, 'router_agent_id'),
    initial_step_id: initial,
    steps,
  };
}

export function parseProjectWorkflows(value: unknown): ProjectWorkflow[] {
  return array(value, workflow);
}
