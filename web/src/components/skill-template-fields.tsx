'use client';

import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { skillTemplateSections, type SkillSections } from '@/domain/skill-template';

export function SkillTemplateFields({ value, onChange }: {
  value: SkillSections; onChange: (key: keyof SkillSections, text: string) => void;
}) {
  return <div className="space-y-6">
    {skillTemplateSections.map((section) => <fieldset key={section.title} className="space-y-3 rounded-lg border p-4">
      <legend className="px-2 font-semibold">{section.title}</legend>
      {section.fields.map(({ key, label, placeholder }) => <Field key={key} label={label}>
        <Textarea rows={3} value={value[key]} placeholder={placeholder}
          onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
    </fieldset>)}
    {([
      ['legacy_instructions', 'Contenido anterior conservado'],
      ['legacy_metadata', 'Metadatos anteriores conservados'],
      ['legacy_description', 'Descripción anterior conservada'],
    ] as const).map(([key, label]) => value[key] && <Field key={key} label={label}>
      <Textarea rows={6} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
    </Field>)}
  </div>;
}
