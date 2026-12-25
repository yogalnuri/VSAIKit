export type PromptSections = {
  role: string; objective: string; context_rule: string; style_rule: string; domain_rules: string;
  technical_summary: string; affected_components: string; estimation: string; risks: string;
  example_input: string; example_output: string; user_instruction: string; title: string;
  client_description: string; architecture_context: string;
  legacy_system: string; legacy_user: string; legacy_documentation: string;
};

export const emptyPromptSections: PromptSections = {
  role: '', objective: '', context_rule: '', style_rule: '', domain_rules: '',
  technical_summary: '', affected_components: '', estimation: '', risks: '',
  example_input: '', example_output: '', user_instruction: '', title: '',
  client_description: '', architecture_context: '',
  legacy_system: '', legacy_user: '', legacy_documentation: '',
};

export const promptTemplateSections: {
  type: PromptType; title: string; fields: { key: keyof PromptSections; label: string; placeholder?: string }[];
}[] = [
  { type: 'system', title: '1. Rol y Objetivo', fields: [
    { key: 'role', label: 'Rol' }, { key: 'objective', label: 'Objetivo y tarea exacta' },
  ] },
  { type: 'system', title: '2. Reglas y Restricciones', fields: [
    { key: 'context_rule', label: 'Contexto permitido y cómo tratar información faltante' },
    { key: 'style_rule', label: 'Estilo de respuesta' }, { key: 'domain_rules', label: 'Reglas de dominio' },
  ] },
  { type: 'system', title: '3. Formato de Salida Obligatorio', fields: [
    { key: 'technical_summary', label: 'Resumen técnico' }, { key: 'affected_components', label: 'Componentes afectados' },
    { key: 'estimation', label: 'Desglose de estimación: formato y columnas' }, { key: 'risks', label: 'Riesgos y dependencias' },
  ] },
  { type: 'system', title: '4. Ejemplo de Referencia (Few-Shot)', fields: [
    { key: 'example_input', label: 'Entrada de ejemplo' },
    { key: 'example_output', label: 'Salida esperada de ejemplo' },
  ] },
  { type: 'user', title: 'Datos dinámicos de entrada', fields: [
    { key: 'user_instruction', label: 'Instrucción de la solicitud' },
    { key: 'title', label: 'Título', placeholder: '{{ticket_title}}' },
    { key: 'client_description', label: 'Descripción del cliente', placeholder: '{{ticket_description}}' },
    { key: 'architecture_context', label: 'Contexto técnico del repositorio / Knowledge', placeholder: '{{architecture_context}}' },
  ] },
];
export type PromptType = 'system' | 'user';

export function sectionsForPromptType(sections: PromptSections, type: PromptType): PromptSections {
  const keys = promptTemplateSections.filter((section) => section.type === type)
    .flatMap((section) => section.fields.map((field) => field.key));
  return {
    ...emptyPromptSections,
    ...Object.fromEntries(keys.map((key) => [key, sections[key]])),
    [`legacy_${type}`]: sections[`legacy_${type}`],
    legacy_documentation: sections.legacy_documentation,
  };
}
