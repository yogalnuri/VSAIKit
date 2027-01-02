'use client';

import type { ReactNode } from 'react';
import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { promptTemplateSections, type PromptSections, type PromptType } from '@/domain/prompt-template';

export function PromptTemplateFields({ value, onChange, type, startIndex = 1, children }: {
  value: PromptSections; onChange: (key: keyof PromptSections, text: string) => void; type: PromptType;
  startIndex?: number; children?: (nextIndex: number) => ReactNode;
}) {
  const sections = promptTemplateSections.filter((section) => section.type === type);
  const preserved = ([
    ['legacy_system', 'Instrucciones anteriores conservadas'],
    ['legacy_user', 'Instrucciones anteriores conservadas'],
    ['legacy_documentation', 'Documentación anterior conservada'],
  ] as const).filter(([key]) => (key === 'legacy_documentation' || key === `legacy_${type}`) && value[key]);
  return <><div className="space-y-6">
    {sections.map((section, index) => <details key={section.title} className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-semibold">{startIndex + index}. {section.title.replace(/^\d+\.\s*/, '')}</summary>
      {section.fields.map(({ key, label, hint, placeholder }) => <Field key={key} label={label} hint={hint}>
        <Textarea rows={3} value={value[key]} placeholder={placeholder}
          onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
    </details>)}
    {preserved.map(([key, label], index) => <details key={key} className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-semibold">{startIndex + sections.length + index}. {label}</summary>
      <Field label={label}>
        <Textarea rows={6} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
      </Field>
    </details>)}
  </div>{children?.(startIndex + sections.length + preserved.length)}</>;
}
