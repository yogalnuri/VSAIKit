'use client';

import { Field } from '@/components/configuration-common';
import { Textarea } from '@/components/ui/textarea';
import { agentTemplateSections, type AgentSections } from '@/domain/agent-template';

export function AgentTemplateFields({ value, onChange }: {
  value: AgentSections; onChange: (key: keyof AgentSections, text: string) => void;
}) {
  return <div className="space-y-6">
    {agentTemplateSections.map((section) => <fieldset key={section.title} className="space-y-3 rounded-lg border p-4">
      <legend className="px-2 font-semibold">{section.title}</legend>
      {section.fields.map(({ key, label }) => <Field key={key} label={label}>
        <Textarea rows={3} value={value[key]} onChange={(event) => onChange(key, event.target.value)} />
      </Field>)}
    </fieldset>)}
    {value.legacy_instructions && <Field label="Contenido anterior conservado">
      <Textarea rows={6} value={value.legacy_instructions}
        onChange={(event) => onChange('legacy_instructions', event.target.value)} />
    </Field>}
  </div>;
}
