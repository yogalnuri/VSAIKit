'use client';

import { useResource } from '@/components/configuration-common';
import type { Role } from '@/application/configuration';
import { RagDefinitionsPanel } from '@/components/rag-definitions-panel';

export function KnowledgePanel({ role = 'developer' }: { role?: Role }) {
  const projects = useResource({ kind: 'list', resource: 'projects' });

  return (
    <div className="space-y-5">
      <RagDefinitionsPanel role={role} projects={projects.data ?? []} onAssigned={() => void projects.reload()} />
    </div>
  );
}
