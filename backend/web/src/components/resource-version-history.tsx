'use client';

import { useServices } from '@/components/services-context';

import { useEffect, useState } from 'react';
import { Notice } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { AgentVersion, PromptVersion, VersionSummary } from '@/domain/configuration';
import { message } from '@/application/configuration';

export function ResourceVersionHistory({ agent, kind, onClose, onSelect }: {
  agent: { id: string; name?: string; version?: number; can_modify?: boolean };
  kind: 'agents' | 'prompts';
  onClose: () => void; onSelect: (version: AgentVersion | PromptVersion) => void;
}) {
  const { agentHistory, promptConfiguration } = useServices();
  const [versions, setVersions] = useState<VersionSummary[] | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const repository = kind === 'agents' ? agentHistory : promptConfiguration;
  useEffect(() => {
    let active = true;
    repository.list(agent.id).then((items) => { if (active) setVersions(items); })
      .catch((reason: unknown) => { if (active) setError(message(reason)); });
    return () => { active = false; };
  }, [agent.id, repository]);
  async function select(version: number) {
    setBusy(true); setError('');
    try { onSelect(await repository.read(agent.id, version)); }
    catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }
  return <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
    <DialogContent className="max-h-[85vh] overflow-y-auto">
      <DialogHeader><DialogTitle>Versiones de {agent.name}</DialogTitle>
        <DialogDescription>Abrir una versión no cambia la publicación activa. Puedes modificarla y guardar un borrador; solo publicar lo activa.</DialogDescription></DialogHeader>
      <Notice error={error} />
      {versions === null && !error && <p>Cargando versiones...</p>}
      {versions?.map((item) => <div key={item.version} className="flex items-center justify-between gap-3 rounded-lg border p-3">
        <div>
          <p className="font-medium">v{item.version}{item.version === agent.version ? ' · Actual' : ''} · {item.is_draft ? 'Borrador' : 'Publicado'}</p>
          <p className="text-xs text-slate-500">{new Date(item.created_at).toLocaleString()}
            {item.source_version !== null ? ` · Basada en v${item.source_version}` : ''}</p>
        </div>
        <Button variant="outline" disabled={busy} onClick={() => void select(item.version)}>
          {agent.can_modify === false ? 'Ver versión' : 'Abrir para modificar'}
        </Button>
      </div>)}
      {versions?.length === 0 && <p>No hay versiones guardadas.</p>}
    </DialogContent>
  </Dialog>;
}
