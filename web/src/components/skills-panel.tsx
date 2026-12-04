'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Textarea } from '@/components/ui/textarea';
import { api, message } from '@/lib/configuration-api';

type Role = 'administrator' | 'manager' | 'developer';
type SkillFormat = 'agent_skill' | 'copilot_instructions' | 'generic_instructions';
type Skill = {
  id: string; name: string; description: string | null; format: SkillFormat;
  entrypoint: string; files: Record<string, string>; is_active: boolean; can_modify: boolean;
};
type SkillForm = Omit<Skill, 'id' | 'description' | 'files' | 'can_modify'> & { description: string; files: string };
const empty: SkillForm = {
  name: '', description: '', format: 'agent_skill', entrypoint: 'SKILL.md',
  files: JSON.stringify({ 'SKILL.md': '' }, null, 2), is_active: true,
};

function parseFiles(value: string): Record<string, string> {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed) ||
      Object.values(parsed).some((content) => typeof content !== 'string')) {
    throw new Error('Los archivos deben ser un objeto JSON de rutas y contenido de texto.');
  }
  return parsed as Record<string, string>;
}

export function SkillsPanel({ role }: { role: Role }) {
  const { data: skills, error: loadError, reload } = useResource<Skill[]>('/skills');
  const [form, setForm] = useState<SkillForm>(empty);
  const [editing, setEditing] = useState<Skill | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const canEdit = editing ? editing.can_modify : role === 'administrator';

  function edit(skill?: Skill) {
    setEditing(skill ?? null);
    setForm(skill ? {
      name: skill.name, description: skill.description ?? '', format: skill.format,
      entrypoint: skill.entrypoint, files: JSON.stringify(skill.files, null, 2), is_active: skill.is_active,
    } : empty);
    setError(''); setSuccess(''); setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      let files: Record<string, string>;
      try { files = parseFiles(form.files); }
      catch { throw new Error('Los archivos deben ser un objeto JSON de rutas y contenido de texto.'); }
      await api<Skill>(editing ? `/skills/${editing.id}` : '/skills', {
        method: editing ? 'PATCH' : 'POST',
        body: { ...form, name: form.name.trim(), description: form.description.trim() || null, files },
      });
      setOpen(false); setSuccess('Skill guardada.'); await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function remove(skill: Skill) {
    if (!window.confirm(`¿Eliminar la skill "${skill.name}" y sus asignaciones?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(`/skills/${skill.id}`, { method: 'DELETE' });
      setSuccess('Skill eliminada.'); await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-5">
    {role === 'administrator' && <div className="flex justify-end"><Button disabled={busy} onClick={() => edit()}>Crear skill</Button></div>}
    <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
    <Card><CardContent>
      {!skills && !loadError ? <p>Cargando skills...</p> : skills?.length === 0 ? <p>No hay skills autorizadas.</p> :
        <Table>
          <TableHeader><TableRow><TableHead>Nombre</TableHead><TableHead>Formato</TableHead><TableHead>Estado</TableHead><TableHead>Acciones</TableHead></TableRow></TableHeader>
          <TableBody>{skills?.map((skill) => <TableRow key={skill.id}>
            <TableCell>{skill.name}</TableCell><TableCell>{skill.format}</TableCell>
            <TableCell>{skill.is_active ? 'Activa' : 'Inactiva'}</TableCell>
            <TableCell><div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" disabled={busy} onClick={() => edit(skill)}>{skill.can_modify ? 'Editar' : 'Ver'}</Button>
              {role === 'administrator' && <Button size="sm" variant="destructive" disabled={busy} onClick={() => void remove(skill)}>Eliminar</Button>}
            </div></TableCell>
          </TableRow>)}</TableBody>
        </Table>}
    </CardContent></Card>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader><DialogTitle>{editing ? (canEdit ? 'Editar skill' : 'Ver skill') : 'Crear skill'}</DialogTitle>
          <DialogDescription>Los archivos son datos; los scripts no se ejecutan automáticamente.</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <Field label="Nombre"><Input required maxLength={100} readOnly={!canEdit} value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
          <Field label="Descripción"><Input readOnly={!canEdit} value={form.description}
            onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
          <Field label="Formato"><select className={selectClass} disabled={!canEdit} value={form.format}
            onChange={(event) => setForm({ ...form, format: event.target.value as SkillFormat })}>
            <option value="agent_skill">Agent Skill (SKILL.md)</option>
            <option value="copilot_instructions">Instrucciones de Copilot</option>
            <option value="generic_instructions">Instrucciones genéricas</option>
          </select></Field>
          <Field label="Archivo principal"><Input required maxLength={512} readOnly={!canEdit} value={form.entrypoint}
            onChange={(event) => setForm({ ...form, entrypoint: event.target.value })} /></Field>
          <Field label="Archivos (JSON: ruta y contenido)"><Textarea rows={10} required readOnly={!canEdit} value={form.files}
            onChange={(event) => setForm({ ...form, files: event.target.value })} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={!canEdit} checked={form.is_active}
            onChange={(event) => setForm({ ...form, is_active: event.target.checked })} /> Skill activa</label>
          <Notice error={error} />
          {canEdit && <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar skill'}</Button>}
        </form>
      </DialogContent>
    </Dialog>
  </div>;
}
