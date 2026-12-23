'use client';

import { useEffect, useState } from 'react';
import type { KnowledgeScope } from '@/domain/configuration';
import type { Publication, PublicationKind, PublishedVersion } from '@/domain/publications';
import { message } from '@/application/configuration';
import { Notice } from '@/components/configuration-common';
import { PublicationBadge } from '@/components/publication-badge';
import { useServices } from '@/components/services-context';
import { Button } from '@/components/ui/button';

export function PublicationControls({ kind, id, scope, refresh = 0, disabled = false, canPublish = true, onPublished }: {
  kind: PublicationKind | 'knowledge'; id?: string; scope?: KnowledgeScope; refresh?: number;
  disabled?: boolean; canPublish?: boolean; onPublished: () => Promise<void> | void;
}) {
  const { configuration } = useServices();
  const [status, setStatus] = useState<Publication>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [versions, setVersions] = useState<PublishedVersion[]>();
  const projectId = scope?.project_id;
  const agentId = scope?.agent_id;
  useEffect(() => {
    let active = true;
    const request = kind === 'knowledge'
      ? configuration.knowledgePublication({ project_id: projectId, agent_id: agentId })
      : id ? configuration.publication(kind, id) : Promise.reject(new Error('Falta el recurso de publicación.'));
    request.then((value) => {
      if (active) { setStatus(value); setError(''); setVersions(undefined); }
    }).catch((reason: unknown) => { if (active) { setStatus(undefined); setError(message(reason)); } });
    return () => { active = false; };
  }, [configuration, kind, id, projectId, agentId, refresh]);

  async function publish() {
    if (!status || status.draft_revision === null) return;
    let review = '';
    if (kind === 'mcp-servers') {
      const installCommand = (status.snapshot as { install_command?: string } | null)?.install_command;
      if (installCommand) review = `\n\nComando de instalación que se mostrará a los usuarios para aprobación:\n${installCommand}`;
    } else if (kind === 'projects' && id) {
      try {
        const preview = await configuration.projectInstallationPreview(id);
        review = preview.requirements.length
          ? `\n\nRequisitos de instalación que los usuarios deberán aprobar:\n${preview.requirements.map((item) => `- ${item.name}${item.command ? `: ${item.command}` : ''}`).join('\n')}`
          : '\n\nEl proyecto no tiene requisitos de instalación.';
      } catch (reason) { setError(message(reason)); return; }
    }
    if (!window.confirm(`¿Publicar v${status.draft_version}? Sustituirá a la versión activa para los nuevos usos.${review}`)) return;
    setBusy(true); setError('');
    try {
      if (kind === 'knowledge') await configuration.publishKnowledge(scope ?? {}, status.draft_revision);
      else if (id) await configuration.publish(kind, id, status.draft_revision);
      const next = kind === 'knowledge' ? await configuration.knowledgePublication(scope ?? {}) :
        id ? await configuration.publication(kind, id) : undefined;
      setStatus(next); setVersions(undefined);
      await onPublished();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function history() {
    if (versions !== undefined) {
      setVersions(undefined);
      setError('');
      return;
    }
    setBusy(true); setError('');
    try {
      if (kind === 'knowledge') setVersions(await configuration.knowledgePublishedVersions(scope ?? {}));
      else if (id) setVersions(await configuration.publishedVersions(kind, id));
      else throw new Error('Falta el recurso de publicación.');
    }
    catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-2">
    <Notice error={error} />
    {status && <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600" role="status">
          {status.published_version === null ? 'Sin versión publicada' :
            <PublicationBadge state="published">Versión activa: v{status.published_version}</PublicationBadge>}
          {status.draft_version !== null &&
            <PublicationBadge state="draft">
              {status.published_version === null ? 'Borrador' : 'Borrador pendiente'}: v{status.draft_version}
            </PublicationBadge>}
        </div>
        <Button type="button" variant="ghost" role="switch" aria-checked={versions !== undefined}
          disabled={disabled || busy} onClick={() => void history()}>
          <span aria-hidden="true" className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${versions !== undefined ? 'bg-primary' : 'bg-input'}`}>
            <span className={`absolute left-0.5 top-0.5 size-4 rounded-full bg-background transition-transform ${versions !== undefined ? 'translate-x-4' : 'translate-x-0'}`} />
          </span>
          Ver publicaciones
        </Button>
      </div>
      {status.draft_version !== null && <p className="text-xs text-slate-500">
        Los cambios no se utilizan hasta publicarlos. Guardar más cambios mantiene la misma versión de borrador.
      </p>}
      {canPublish && status.draft_revision !== null && <Button type="button" disabled={disabled || busy} onClick={() => void publish()}>
        Publicar v{status.draft_version}
      </Button>}
      {versions && (versions.length === 0 ? <p className="text-sm text-slate-500">No hay publicaciones.</p> :
        <ul className="space-y-1 text-sm">{versions.map((version) => <li key={version.version}>
        v{version.version} · {new Date(version.published_at).toLocaleString()}
        {version.version === status.published_version ? ' · Activa' : ''}
      </li>)}</ul>)}
    </>}
  </div>;
}
