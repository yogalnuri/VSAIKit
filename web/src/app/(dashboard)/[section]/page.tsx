import { notFound, redirect } from 'next/navigation';

import { AgentsPanel } from '@/components/agents-panel';
import { KnowledgePanel } from '@/components/knowledge-panel';
import { MCPPanel } from '@/components/mcp-panel';
import { LLMProvidersPanel } from '@/components/llm-providers-panel';
import { ModelsPanel } from '@/components/models-panel';
import { PromptsPanel } from '@/components/prompts-panel';
import { ProjectsPanel } from '@/components/projects-panel';
import { Badge } from '@/components/ui/badge';
import { BackendUnavailable } from '@/components/backend-unavailable';
import { sections } from '@/components/navigation';
import { currentUser, type User } from '@/lib/session';

const panels = {
  agents: AgentsPanel, prompts: PromptsPanel, models: ModelsPanel,
  mcp: MCPPanel, knowledge: KnowledgePanel,
  projects: ProjectsPanel,
};

export default async function SectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  const current = sections.find((item) => item.path === `/${section}`);
  const Panel = Object.entries(panels).find(([path]) => path === section)?.[1];
  if (!current || !Panel) notFound();
  let user: User | null;
  try {
    user = await currentUser();
  } catch (error) {
    console.error('Unable to verify backend session', error instanceof Error ? error.name : 'Error');
    return <BackendUnavailable />;
  }
  if (!user) redirect('/login');
  if (['projects', 'knowledge'].includes(section) && user.role !== 'administrator' && user.role !== 'manager') notFound();
  const Icon = current.icon;
  return (
    <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 lg:px-12 lg:py-12">
      <div className="mb-10 flex items-center justify-between border-b border-slate-200 pb-6">
        <p className="text-sm font-medium text-slate-500">Espacio de trabajo <span className="px-2">/</span> {current.label}</p>
        <Badge variant="outline" className="border-indigo-200 bg-indigo-50 text-indigo-700">Fase 3</Badge>
      </div>
      <div className="flex items-start gap-4">
        <div className="rounded-xl bg-indigo-100 p-3 text-indigo-700"><Icon className="size-6" /></div>
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-950">{current.label}</h1>
          <p className="mt-2 text-slate-600">{current.description}</p>
        </div>
      </div>
      <div className="mt-10">{section === 'agents' ? <AgentsPanel role={user.role ?? 'developer'} /> :
        section === 'prompts' ? <PromptsPanel role={user.role ?? 'developer'} /> :
        section === 'models' ? <><ModelsPanel role={user.role ?? 'developer'} /><LLMProvidersPanel role={user.role ?? 'developer'} /></> :
        section === 'mcp' ? <MCPPanel role={user.role ?? 'developer'} /> :
        section === 'knowledge' ? <KnowledgePanel role={user.role ?? 'developer'} /> : <Panel />}</div>
    </div>
  );
}
