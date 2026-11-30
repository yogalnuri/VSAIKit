import {
  Bot, Boxes, ChartNoAxesCombined, Database, FileText, Plug, Workflow,
} from 'lucide-react';

export const sections = [
  { path: '/playground', label: 'Playground', icon: Workflow, description: 'Prueba y supervisa los flujos de agentes.' },
  { path: '/agents', label: 'Agentes', icon: Bot, description: 'Configura los roles y sus capacidades.' },
  { path: '/prompts', label: 'Prompts', icon: FileText, description: 'Gestiona plantillas y versiones de prompts.' },
  { path: '/models', label: 'Modelos IA', icon: Boxes, description: 'Administra los modelos y proveedores de IA.' },
  { path: '/mcp', label: 'Servidores MCP', icon: Plug, description: 'Configura los servidores y herramientas MCP.' },
  { path: '/knowledge', label: 'Knowledge (RAG)', icon: Database, description: 'Gestiona la documentación de la base de conocimiento.' },
  { path: '/history', label: 'Historial / Métricas', icon: ChartNoAxesCombined, description: 'Consulta ejecuciones y métricas de uso.' },
] as const;
