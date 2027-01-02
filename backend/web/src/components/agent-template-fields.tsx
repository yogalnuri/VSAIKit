'use client';

import type { ReactNode } from 'react';
import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { agentTemplateSections, type AgentSections } from '@/domain/agent-template';

export function AgentTemplateFields({ value, onChange, startIndex = 1, responseFormat }: {
  value: AgentSections; onChange: (key: keyof AgentSections, text: string) => void; startIndex?: number;
  responseFormat?: ReactNode;
}) {
  return <div className="space-y-3">
    {agentTemplateSections.map((section, index) => <details key={section.title} className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-medium">{startIndex + index}. {section.title.replace(/^\d+\.\s*/, '')}</summary>
      {section.fields.map(({ key, label, hint }) => <Field key={key} label={label} hint={hint}>

        <Textarea rows={3} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
      {section.fields.some(({ key }) => key === 'change_summary') && responseFormat}
    </details>)}
  </div>;
}
