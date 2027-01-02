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
  type: PromptType; title: string; fields: { key: keyof PromptSections; label: string; hint: string; placeholder?: string }[];
}[] = [
  { type: 'system', title: '1. Rol y Objetivo', fields: [
    { key: 'role', label: 'Rol', hint: 'Quién es el agente: su identidad y función.' },
    { key: 'objective', label: 'Objetivo y tarea exacta', hint: 'Qué debe conseguir el agente, con el mayor detalle posible.' },
  ] },
  { type: 'system', title: '2. Reglas y Restricciones', fields: [
    { key: 'context_rule', label: 'Contexto permitido y cómo tratar información faltante', hint: 'Qué contexto puede usar y qué hacer si le falta información. Evita que invente datos.' },
    { key: 'style_rule', label: 'Estilo de respuesta', hint: 'Tono, idioma, formato y estructura de la respuesta.' },
    { key: 'domain_rules', label: 'Reglas de dominio', hint: 'Restricciones del dominio: seguridad, alcance y límites de actuación.' },
  ] },
  { type: 'system', title: '3. Formato de Salida Obligatorio', fields: [
    { key: 'technical_summary', label: 'Resumen técnico', hint: 'Cómo debe resumir técnicamente el caso o el sistema.' },
    { key: 'affected_components', label: 'Componentes afectados', hint: 'Cómo debe listar los módulos o servicios afectados.' },
    { key: 'estimation', label: 'Desglose de estimación: formato y columnas', hint: 'Formato y columnas de la estimación de esfuerzo, si aplica.' },
    { key: 'risks', label: 'Riesgos y dependencias', hint: 'Cómo debe listar riesgos y dependencias y su mitigación.' },
  ] },
  { type: 'system', title: '4. Ejemplo de Referencia (Few-Shot)', fields: [
    { key: 'example_input', label: 'Entrada de ejemplo', hint: 'Ejemplo de entrada que recibirá el agente. Sirve de referencia.' },
    { key: 'example_output', label: 'Salida esperada de ejemplo', hint: 'Ejemplo de la respuesta que se espera para la entrada anterior.' },
  ] },
  { type: 'user', title: 'Datos dinámicos de entrada', fields: [
    { key: 'user_instruction', label: 'Instrucción de la solicitud', hint: 'Instrucción concreta que acompaña a cada uso del prompt.' },
    { key: 'title', label: 'Título', hint: 'Título de la solicitud. Puedes usar variables entre llaves dobles.', placeholder: '{{ticket_title}}' },
    { key: 'client_description', label: 'Descripción del cliente', hint: 'Contexto del cliente o del negocio que se inyecta en la solicitud.', placeholder: '{{ticket_description}}' },
    { key: 'architecture_context', label: 'Contexto técnico del repositorio / Knowledge', hint: 'Contexto técnico o de conocimiento que se inyecta en la solicitud.', placeholder: '{{architecture_context}}' },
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
