export type SkillFormat = 'agent_skill' | 'copilot_instructions' | 'generic_instructions';

export type SkillSections = {
  use_case_1: string; use_case_2: string; exclusions: string;
  references: string; assets: string; scripts: string;
  inspection: string; model_generation: string; schema_generation: string; router_generation: string;
  registration: string; testing: string; validation: string;
  type_quality: string; sensitive_quality: string; test_quality: string;
};

export const emptySkillSections: SkillSections = {
  use_case_1: '', use_case_2: '', exclusions: '', references: '', assets: '', scripts: '',
  inspection: '', model_generation: '', schema_generation: '', router_generation: '',
  registration: '', testing: '', validation: '',
  type_quality: '', sensitive_quality: '', test_quality: '',
};

export const skillTemplateSections: {
  title: string; fields: { key: keyof SkillSections; label: string; hint: string; placeholder?: string }[];
}[] = [
  { title: '1. Cuándo activar esta Skill', fields: [
    { key: 'use_case_1', label: 'Caso de uso 1', hint: 'Primera situación en la que el agente debe activar esta skill.' },
    { key: 'use_case_2', label: 'Caso de uso 2', hint: 'Segunda situación en la que debe activarse la skill.' },
    { key: 'exclusions', label: 'No utilizar si / exclusiones', hint: 'Casos en los que la skill no debe usarse aunque parezca aplicable.' },
  ] },
  { title: '2. Recursos incluidos en esta carpeta', fields: [
    { key: 'references', label: 'Referencias: archivo y qué contiene', hint: 'Documentos de referencia incluidos en la skill y su contenido.', placeholder: 'references/convenciones.md: reglas del proyecto' },
    { key: 'assets', label: 'Assets: plantilla y para qué sirve', hint: 'Plantillas o recursos que usa la skill y su finalidad.', placeholder: 'assets/router.py: plantilla base' },
    { key: 'scripts', label: 'Scripts: archivo y cómo utilizarlo', hint: 'Scripts incluidos, qué comprueban o generan y cómo se ejecutan.', placeholder: 'scripts/validador.py: comprobaciones de estructura' },
  ] },
  { title: '3. Procedimiento Paso a Paso', fields: [
    { key: 'inspection', label: '1. Inspección previa', hint: 'Qué revisar antes de actuar (estado actual, archivos existentes).' },
    { key: 'model_generation', label: '2. Generación de capas: modelo', hint: 'Pasos para generar el modelo de datos. Déjalo vacío si no aplica.' },
    { key: 'schema_generation', label: '3. Generación de capas: esquemas Create, Update y Read', hint: 'Pasos para generar los esquemas de entrada y salida. Déjalo vacío si no aplica.' },
    { key: 'router_generation', label: '4. Generación de capas: router y autenticación', hint: 'Pasos para generar rutas o endpoints y su control de acceso. Déjalo vacío si no aplica.' },
    { key: 'registration', label: '5. Registro', hint: 'Cómo registrar o exponer lo generado en la aplicación.' },
    { key: 'testing', label: '6. Testing: casos a cubrir', hint: 'Casos de prueba que deben existir para validar el resultado.' },
    { key: 'validation', label: '7. Validación: comando y resultado esperado', hint: 'Comando de validación y qué resultado indica que todo está bien.' },
  ] },
  { title: '4. Criterios de Calidad', fields: [
    { key: 'type_quality', label: 'Tipos explícitos y validaciones', hint: 'Exigencias de tipado y validación de datos.' },
    { key: 'sensitive_quality', label: 'Protección de campos sensibles en Read', hint: 'Qué campos sensibles no deben aparecer en las respuestas.' },
    { key: 'test_quality', label: 'Tests: advertencias, errores y resultado esperado', hint: 'Qué deben comprobar los tests y qué resultado se espera.' },
  ] },
];

export type SkillChanges = {
  expected_draft_revision?: number; expected_published_version?: number;
  name: string; description: string | null; title: string; license: string; compatibility: string;
  tools: string[]; skill_sections: SkillSections;
  allowed_mcp_ids: string[]; mcp_tools_json: Record<string, string[]>;
  format: SkillFormat; entrypoint: string; files: Record<string, string>; is_active: boolean; is_draft: boolean;
  install_command?: string;
};
