export type AgentSections = {
  technical_role: string; objective: string;
  stack: string; architecture: string; standards: string;
  analysis: string; planning: string; implementation: string; verification: string;
  do: string; dont: string; human_in_the_loop: string;
  change_summary: string; verification_results: string; next_steps: string;
  legacy_instructions: string;
};

export const emptyAgentSections: AgentSections = {
  technical_role: '', objective: '', stack: '', architecture: '', standards: '',
  analysis: '', planning: '', implementation: '', verification: '',
  do: '', dont: '', human_in_the_loop: '', change_summary: '',
  verification_results: '', next_steps: '', legacy_instructions: '',
};

export const agentTemplateSections: {
  title: string; fields: { key: keyof AgentSections; label: string }[];
}[] = [
  { title: '1. Rol y Especialidad', fields: [
    { key: 'technical_role', label: 'Rol técnico y especialidad' },
    { key: 'objective', label: 'Objetivo principal' },
  ] },
  { title: '2. Contexto del Proyecto y Convenciones', fields: [
    { key: 'stack', label: 'Stack principal' },
    { key: 'architecture', label: 'Arquitectura' },
    { key: 'standards', label: 'Estándares obligatorios' },
  ] },
  { title: '3. Flujo de Trabajo (Workflow)', fields: [
    { key: 'analysis', label: 'Análisis' }, { key: 'planning', label: 'Planificación' },
    { key: 'implementation', label: 'Implementación' }, { key: 'verification', label: 'Verificación' },
  ] },
  { title: '4. Reglas y Guardrails (Límites)', fields: [
    { key: 'do', label: 'Hacer' }, { key: 'dont', label: 'No hacer' },
    { key: 'human_in_the_loop', label: 'Human-in-the-Loop: cuándo pedir confirmación' },
  ] },
  { title: '5. Formato de Respuesta', fields: [
    { key: 'change_summary', label: 'Resumen de cambios' },
    { key: 'verification_results', label: 'Resultado de verificación' },
    { key: 'next_steps', label: 'Siguientes pasos' },
  ] },
];
