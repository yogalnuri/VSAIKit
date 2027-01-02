export type AgentSections = {
  technical_role: string; objective: string;
  stack: string; architecture: string; standards: string;
  analysis: string; planning: string; implementation: string; verification: string;
  do: string; dont: string; human_in_the_loop: string;
  change_summary: string; verification_results: string; next_steps: string;
};

export const emptyAgentSections: AgentSections = {
  technical_role: '', objective: '', stack: '', architecture: '', standards: '',
  analysis: '', planning: '', implementation: '', verification: '',
  do: '', dont: '', human_in_the_loop: '', change_summary: '',
  verification_results: '', next_steps: '',
};

export const agentTemplateSections: {
  title: string; fields: { key: keyof AgentSections; label: string; hint: string }[];
}[] = [
  { title: '1. Rol y Especialidad', fields: [
    { key: 'technical_role', label: 'Rol técnico y especialidad', hint: 'Función técnica del agente (p. ej. revisor de código, analista QA).' },
    { key: 'objective', label: 'Objetivo principal', hint: 'Qué debe conseguir el agente en cada petición.' },
  ] },
  { title: '2. Contexto del Proyecto y Convenciones', fields: [
    { key: 'stack', label: 'Stack principal', hint: 'Tecnologías con las que trabaja el agente.' },
    { key: 'architecture', label: 'Arquitectura', hint: 'Arquitectura que debe respetar al responder o generar código.' },
    { key: 'standards', label: 'Estándares obligatorios', hint: 'Convenciones y normas que no puede incumplir.' },
  ] },
  { title: '3. Flujo de Trabajo (Workflow)', fields: [
    { key: 'analysis', label: 'Análisis', hint: 'Cómo debe analizar la petición antes de actuar.' },
    { key: 'planning', label: 'Planificación', hint: 'Cómo debe planificar el trabajo antes de ejecutarlo.' },
    { key: 'implementation', label: 'Implementación', hint: 'Cómo debe ejecutar o generar el resultado.' },
    { key: 'verification', label: 'Verificación', hint: 'Cómo debe comprobar que su resultado es correcto.' },
  ] },
  { title: '4. Reglas y Guardrails (Límites)', fields: [
    { key: 'do', label: 'Hacer', hint: 'Acciones que el agente sí debe realizar.' },
    { key: 'dont', label: 'No hacer', hint: 'Acciones que el agente no debe realizar nunca.' },
    { key: 'human_in_the_loop', label: 'Human-in-the-Loop: cuándo pedir confirmación', hint: 'Situaciones en las que debe parar y pedir confirmación al usuario.' },
  ] },
  { title: '5. Formato de Respuesta', fields: [
    { key: 'change_summary', label: 'Resumen de cambios', hint: 'Cómo debe presentar los cambios realizados.' },
    { key: 'verification_results', label: 'Resultado de verificación', hint: 'Cómo debe presentar el resultado de las comprobaciones.' },
    { key: 'next_steps', label: 'Siguientes pasos', hint: 'Cómo debe proponer los siguientes pasos.' },
  ] },
];
