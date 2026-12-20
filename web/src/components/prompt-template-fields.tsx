'use client';

import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { promptTemplateSections, type PromptSections, type PromptType } from '@/domain/prompt-template';

export function PromptTemplateFields({ value, onChange, type }: {
  value: PromptSections; onChange: (key: keyof PromptSections, text: string) => void; type: PromptType;
}) {
  return <div className="space-y-6">
    {promptTemplateSections.filter((section) => section.type === type).map((section) => <details key={section.title} className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-semibold">{section.title}</summary>
      {section.fields.map(({ key, label, placeholder }) => <Field key={key} label={label}>
        <Textarea rows={3} value={value[key]} placeholder={placeholder}
          onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
    </details>)}
    {([
      ['legacy_system', 'Instrucciones anteriores conservadas'],
      ['legacy_user', 'Instrucciones anteriores conservadas'],
      ['legacy_documentation', 'Documentación anterior conservada'],
    ] as const).filter(([key]) => key === 'legacy_documentation' || key === `legacy_${type}`)
      .map(([key, label]) => value[key] && <details key={key} className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-semibold">{label}</summary>
      <Field label={label}>
        <Textarea rows={6} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
      </Field>
    </details>)}
  </div>;
}
