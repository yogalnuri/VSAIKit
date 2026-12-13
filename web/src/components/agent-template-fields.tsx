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
      <summary className="cursor-pointer font-medium">{startIndex + index}. {section.title}</summary>
      {section.fields.map(({ key, label }) => <Field key={key} label={label}>
        <Textarea rows={3} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
      {section.fields.some(({ key }) => key === 'change_summary') && responseFormat}
    </details>)}
    {value.legacy_instructions && <details className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-medium">{startIndex + agentTemplateSections.length}. Contenido anterior conservado</summary>
      <Field label="Contenido anterior conservado">
        <Textarea rows={6} value={value.legacy_instructions}
          onChange={(event) => onChange('legacy_instructions', event.target.value)} />
      </Field>
    </details>}
  </div>;
}
