'use client';

import { ResourcePanel } from '@/components/resource-panel';

export function PromptsPanel({ role = 'developer' }: { role?: 'administrator' | 'manager' | 'developer' }) {
  return <ResourcePanel kind="prompts" role={role} />;
}
