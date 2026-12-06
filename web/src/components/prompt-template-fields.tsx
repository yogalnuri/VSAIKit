'use client';

import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { promptTemplateSections, type PromptSections } from '@/domain/prompt-template';

export function PromptTemplateFields({ value, onChange }: {
  value: PromptSections; onChange: (key: keyof PromptSections, text: string) => void;
}) {
  return <div className="space-y-6">
    {promptTemplateSections.map((section) => <fieldset key={section.title} className="space-y-3 rounded-lg border p-4">
      <legend className="px-2 font-semibold">{section.title}</legend>
      {section.fields.map(({ key, label, placeholder }) => <Field key={key} label={label}>
        <Textarea rows={3} value={value[key]} placeholder={placeholder}
          onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
    </fieldset>)}
    {([
      ['legacy_system', 'Instrucciones SYSTEM anteriores conservadas'],
      ['legacy_user', 'Instrucciones USER anteriores conservadas'],
      ['legacy_documentation', 'Documentación anterior conservada'],
    ] as const).map(([key, label]) => value[key] && <Field key={key} label={label}>
      <Textarea rows={6} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
    </Field>)}
  </div>;
}
