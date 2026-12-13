export type SkillFormat = 'agent_skill' | 'copilot_instructions' | 'generic_instructions';

export type SkillSections = {
  use_case_1: string; use_case_2: string; exclusions: string;
  references: string; assets: string; scripts: string;
  inspection: string; model_generation: string; schema_generation: string; router_generation: string;
  registration: string; testing: string; validation: string;
  type_quality: string; sensitive_quality: string; test_quality: string;
  legacy_instructions: string; legacy_metadata: string; legacy_description: string;
};

export const emptySkillSections: SkillSections = {
  use_case_1: '', use_case_2: '', exclusions: '', references: '', assets: '', scripts: '',
  inspection: '', model_generation: '', schema_generation: '', router_generation: '',
  registration: '', testing: '', validation: '',
  type_quality: '', sensitive_quality: '', test_quality: '',
  legacy_instructions: '', legacy_metadata: '', legacy_description: '',
};

export const skillTemplateSections: {
  title: string; fields: { key: keyof SkillSections; label: string; placeholder?: string }[];
}[] = [
  { title: '1. Cuándo activar esta Skill', fields: [
    { key: 'use_case_1', label: 'Caso de uso 1' }, { key: 'use_case_2', label: 'Caso de uso 2' },
    { key: 'exclusions', label: 'No utilizar si / exclusiones' },
  ] },
  { title: '2. Recursos incluidos en esta carpeta', fields: [
    { key: 'references', label: 'Referencias: archivo y qué contiene', placeholder: 'references/convenciones.md: reglas del proyecto' },
    { key: 'assets', label: 'Assets: plantilla y para qué sirve', placeholder: 'assets/router.py: plantilla base' },
    { key: 'scripts', label: 'Scripts: archivo y cómo utilizarlo', placeholder: 'scripts/validador.py: comprobaciones de estructura' },
  ] },
  { title: '3. Procedimiento Paso a Paso', fields: [
    { key: 'inspection', label: '1. Inspección previa' },
    { key: 'model_generation', label: '2. Generación de capas: modelo' },
    { key: 'schema_generation', label: '2. Generación de capas: esquemas Create, Update y Read' },
    { key: 'router_generation', label: '2. Generación de capas: router y autenticación' },
    { key: 'registration', label: '3. Registro' }, { key: 'testing', label: '4. Testing: casos a cubrir' },
    { key: 'validation', label: '5. Validación: comando y resultado esperado' },
  ] },
  { title: '4. Criterios de Calidad', fields: [
    { key: 'type_quality', label: 'Tipos explícitos y validaciones' },
    { key: 'sensitive_quality', label: 'Protección de campos sensibles en Read' },
    { key: 'test_quality', label: 'Tests: advertencias, errores y resultado esperado' },
  ] },
];

export type SkillChanges = {
  expected_draft_revision?: number;
  name: string; description: string | null; title: string; license: string; compatibility: string;
  tools: string[]; skill_sections: SkillSections;
  allowed_mcp_ids: string[]; mcp_tools_json: Record<string, string[]>;
  format: SkillFormat; entrypoint: string; files: Record<string, string>; is_active: boolean; is_draft: boolean;
};
