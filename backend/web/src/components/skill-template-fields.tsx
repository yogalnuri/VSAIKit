'use client';

import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { skillTemplateSections, type SkillSections } from '@/domain/skill-template';

export function SkillTemplateFields({ value, onChange }: {
  value: SkillSections; onChange: (key: keyof SkillSections, text: string) => void;
}) {
  return <div className="space-y-6">
    {skillTemplateSections.map((section) => <details key={section.title} className="space-y-3 rounded-lg border p-4">
      <summary className="cursor-pointer font-semibold">{section.title}</summary>
      {section.fields.map(({ key, label, hint, placeholder }) => <Field key={key} label={label} hint={hint}>
        <Textarea rows={3} value={value[key]} placeholder={placeholder}
          onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
    </details>)}
  </div>;
}
