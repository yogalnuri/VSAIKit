'use client';

import { ResourcePanel } from '@/components/resource-panel';

export function AgentsPanel({ role = 'developer' }: { role?: 'administrator' | 'manager' | 'developer' }) {
  return <ResourcePanel kind="agents" role={role} />;
}
