import {
  Bot, Boxes, Database, FileText, FolderKanban, Plug,
} from 'lucide-react';

export const sections = [
  { path: '/projects', label: 'Proyectos', icon: FolderKanban, description: 'Asigna recursos y capacidades específicas a los agentes de cada proyecto.' },
  { path: '/agents', label: 'Agentes', icon: Bot, description: 'Configura los roles y sus capacidades.' },
  { path: '/prompts', label: 'Prompts', icon: FileText, description: 'Gestiona plantillas y versiones de prompts.' },
  { path: '/models', label: 'Modelos IA', icon: Boxes, description: 'Administra los modelos y proveedores de IA.' },
  { path: '/mcp', label: 'Servidores MCP', icon: Plug, description: 'Configura los servidores y herramientas MCP.' },
  { path: '/knowledge', label: 'Knowledge (RAG)', icon: Database, description: 'Gestiona la documentación de la base de conocimiento.' },
] as const;
