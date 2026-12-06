'use client';

import { ResourcePanel } from '@/components/resource-panel';

export function SkillsPanel({ role }: { role: 'administrator' | 'manager' | 'developer' }) {
  return <ResourcePanel kind="skills" role={role} />;
}
