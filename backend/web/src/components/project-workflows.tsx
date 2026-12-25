'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { message, nextDraftRevision } from '@/application/configuration';
import { Field, Notice, selectClass } from '@/components/configuration-common';
import { ResourceCombo } from '@/components/resource-combo';
import { useServices } from '@/components/services-context';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import type { Project, ProjectWorkflow, WorkflowDefinition, WorkflowStep } from '@/domain/projects';
import { PublicationControls } from '@/components/publication-controls';

function newStep(): WorkflowStep {
  return { id: crypto.randomUUID(), name: '', instructions: '', agent_ids: [], transitions: [] };
}

export function ProjectWorkflows({ project, agentName, onClose, onPublished }: {
  project: Project; agentName: (id: string) => string; onClose: () => void; onPublished?: () => void;
}) {
  const { projectConfiguration, configuration } = useServices();
  const [workflows, setWorkflows] = useState<ProjectWorkflow[]>();
  const [editing, setEditing] = useState<ProjectWorkflow>();
  const [form, setForm] = useState<WorkflowDefinition>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [workingProject, setWorkingProject] = useState(project);
  const [publicationRefresh, setPublicationRefresh] = useState(0);
  const agents = workingProject.agents.map(({ agent_id }) => ({ id: agent_id, name: agentName(agent_id) }));

  useEffect(() => {
    let active = true;
    Promise.all([projectConfiguration.workflows(project.id), configuration.publication('projects', project.id)]).then(([value, publication]) => {
      if (active) {
        setWorkflows(publication.snapshot?.workflows ?? value);
        setWorkingProject(publication.snapshot ?? project);
      }
    }).catch((reason: unknown) => { if (active) setError(message(reason)); });
    return () => { active = false; };
  }, [project, projectConfiguration, configuration]);

  function edit(workflow?: ProjectWorkflow) {
    setEditing(workflow);
    if (workflow) {
      setForm(structuredClone({
        name: workflow.name, router_agent_id: workflow.router_agent_id,
        initial_step_id: workflow.initial_step_id, steps: workflow.steps,
      }));
    } else {
      const step = newStep();
      setForm({ name: '', router_agent_id: '', initial_step_id: step.id, steps: [step] });
    }
    setError('');
  }

  function updateStep(id: string, changes: Partial<WorkflowStep>) {
    setForm((current) => current && {
      ...current, steps: current.steps.map((step) => step.id === id ? { ...step, ...changes } : step),
    });
  }

  async function save(publish: boolean) {
    if (!form) return;
    if (publish && !window.confirm('Se publicarán todos los cambios pendientes del proyecto, incluidos sus flujos y asignaciones. ¿Continuar?')) return;
    setBusy(true); setError('');
    let saved = false;
    let published = false;
    try {
      const before = publish ? await configuration.publication('projects', project.id) : undefined;
      const workflow = await projectConfiguration.saveWorkflow(project.id, form, editing);
      saved = true;
      setEditing(workflow);
      setWorkflows((current) => [...(current ?? []).filter((item) => item.id !== workflow.id), workflow]);
      setPublicationRefresh((value) => value + 1);
      if (before) {
        const after = await configuration.publication('projects', project.id);
        await configuration.publish('projects', project.id, nextDraftRevision(before, after));
        published = true;
        setWorkflows(await projectConfiguration.workflows(project.id));
      }
      setForm(undefined); setEditing(undefined);
      setPublicationRefresh((value) => value + 1);
      if (published) onPublished?.();
    } catch (reason) {
      setError(published ? `Proyecto publicado, pero no se pudieron actualizar los flujos: ${message(reason)}` :
        saved && publish ? `Flujo guardado en borrador, pero no se pudo publicar el proyecto: ${message(reason)}` : message(reason));
    }
    finally { setBusy(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void save(false);
  }

  async function remove(workflow: ProjectWorkflow) {
    if (!window.confirm(`¿Eliminar el flujo "${workflow.name}"?`)) return;
    setBusy(true); setError('');
    try {
      await projectConfiguration.removeWorkflow(project.id, workflow.id);
      setWorkflows((current) => current?.filter((item) => item.id !== workflow.id));
      setPublicationRefresh((value) => value + 1);
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
    <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
      <DialogHeader><DialogTitle>Flujos de {project.name}</DialogTitle>
        <DialogDescription>Los cambios de flujos forman parte del borrador del proyecto. La definición publicada se mantiene hasta publicar el proyecto.
          La ejecución desde VS Code todavía no está disponible.</DialogDescription>
      </DialogHeader>
      <Notice error={error} />
      <PublicationControls kind="projects" id={project.id} refresh={publicationRefresh} disabled={busy || Boolean(form)}
        onPublished={async () => {
          setWorkflows(await projectConfiguration.workflows(project.id));
          setPublicationRefresh((value) => value + 1);
          onPublished?.();
        }} />
      {!workflows && !error && <p role="status">Cargando flujos...</p>}
      {!form && workflows && <div className="space-y-3">
        {workflows.length === 0 && <p>No hay flujos definidos.</p>}
        {workflows.map((workflow) => <div key={workflow.id} className="flex flex-wrap items-center gap-2 rounded border p-3">
          <span className="mr-auto">{workflow.name} · {workflow.steps.length} pasos · v{workflow.version}</span>
          <Button type="button" variant="outline" disabled={busy} onClick={() => edit(workflow)}>Modificar</Button>
          <Button type="button" variant="destructive" disabled={busy} onClick={() => void remove(workflow)}>Eliminar</Button>
        </div>)}
        <Button type="button" disabled={busy || agents.length === 0} onClick={() => edit()}>Nuevo flujo</Button>
        {agents.length === 0 && <p>Asigna primero agentes al proyecto.</p>}
      </div>}
      {form && <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-slate-500">Para guardar el flujo, indica su nombre, el agente principal y al menos un paso con nombre y agente.</p>
        <fieldset disabled={busy} className="space-y-4">
          <Field label="Nombre del flujo"><Input required maxLength={200} value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
          <Field label="Agente principal"><select required className={selectClass} value={form.router_agent_id}
            onChange={(event) => setForm({ ...form, router_agent_id: event.target.value })}>
            <option value="">Selecciona un agente</option>
            {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
          </select></Field>
          <Field label="Paso inicial"><select className={selectClass} value={form.initial_step_id}
            onChange={(event) => setForm({ ...form, initial_step_id: event.target.value })}>
            {form.steps.map((step, index) => <option key={step.id} value={step.id}>{step.name || `Paso ${index + 1}`}</option>)}
          </select></Field>
          {form.steps.map((step, index) => <section key={step.id} className="space-y-3 rounded border p-4">
            <div className="flex items-center justify-between"><h3 className="font-semibold">Paso {index + 1}</h3>
              <Button type="button" variant="outline" disabled={form.steps.length === 1} onClick={() => {
                const steps = form.steps.filter((item) => item.id !== step.id).map((item) => ({
                  ...item, transitions: item.transitions.filter((transition) => transition.target_step_id !== step.id),
                }));
                setForm({ ...form, steps, initial_step_id: form.initial_step_id === step.id ? steps[0].id : form.initial_step_id });
              }}>Quitar paso</Button>
            </div>
            <Field label="Nombre del paso"><Input required maxLength={200} value={step.name}
              onChange={(event) => updateStep(step.id, { name: event.target.value })} /></Field>
            <Field label="Instrucciones"><Textarea maxLength={20000} value={step.instructions}
              onChange={(event) => updateStep(step.id, { instructions: event.target.value })} /></Field>
            <ResourceCombo label="Agentes del paso (en paralelo)" items={agents} ids={step.agent_ids}
              onChange={(ids) => {
                if (ids.length <= 20) updateStep(step.id, { agent_ids: ids });
                else setError('Cada paso admite como máximo 20 agentes.');
              }} />
            {step.agent_ids.length === 0 && <p className="text-sm text-amber-700">Selecciona al menos un agente.</p>}
            <h4 className="font-medium">Transiciones</h4>
            {step.transitions.map((transition, transitionIndex) => <div key={transitionIndex} className="space-y-2 rounded border p-3">
              <Field label="Paso de destino"><select className={selectClass} value={transition.target_step_id}
                onChange={(event) => updateStep(step.id, { transitions: step.transitions.map((item, i) =>
                  i === transitionIndex ? { ...item, target_step_id: event.target.value } : item) })}>
                {form.steps.map((target, i) => <option key={target.id} value={target.id}>{target.name || `Paso ${i + 1}`}</option>)}
              </select></Field>
              <Field label="Condición en lenguaje natural"><Input required maxLength={2000} value={transition.condition}
                onChange={(event) => updateStep(step.id, { transitions: step.transitions.map((item, i) =>
                  i === transitionIndex ? { ...item, condition: event.target.value } : item) })} /></Field>
              <Button type="button" variant="outline" onClick={() => updateStep(step.id, {
                transitions: step.transitions.filter((_, i) => i !== transitionIndex),
              })}>Quitar transición</Button>
            </div>)}
            <Button type="button" variant="outline" disabled={step.transitions.length >= 100} onClick={() =>
              updateStep(step.id, { transitions: [...step.transitions, { target_step_id: form.steps[0].id, condition: '' }] })}>
              Añadir transición
            </Button>
            <p className="text-xs text-slate-500">Sin transiciones, el flujo termina en este paso.</p>
          </section>)}
          <Button type="button" variant="outline" disabled={form.steps.length >= 100} onClick={() =>
            setForm({ ...form, steps: [...form.steps, newStep()] })}>Añadir paso</Button>
        </fieldset>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={busy || form.steps.some((step) => step.agent_ids.length === 0)}>Guardar flujo en borrador</Button>
          <Button type="button" disabled={busy || form.steps.some((step) => step.agent_ids.length === 0)} onClick={(event) => {
            if (event.currentTarget.form?.reportValidity()) void save(true);
          }}>Guardar y publicar proyecto</Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => setForm(undefined)}>Cancelar</Button>
        </div>
      </form>}
    </DialogContent>
  </Dialog>;
}
