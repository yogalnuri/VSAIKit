'use client';

import { createContext, useContext, type ReactNode } from 'react';
import type { ConfigurationPort } from '@/application/configuration';
import type { AuthenticationPort } from '@/application/authentication';
import type { PlaygroundPort } from '@/application/playground';
import type { AgentConfiguration, AgentHistory } from '@/application/agents';
import type { ProjectConfiguration } from '@/application/projects';
import type { PromptConfiguration } from '@/application/prompts';
import type { SkillConfiguration } from '@/application/skills';
import type { Knowledge } from '@/application/knowledge';

export type Services = {
  configuration: ConfigurationPort; authentication: AuthenticationPort; playground: PlaygroundPort;
  agentConfiguration: AgentConfiguration; agentHistory: AgentHistory; projectConfiguration: ProjectConfiguration;
  promptConfiguration: PromptConfiguration; skillConfiguration: SkillConfiguration;
  knowledge: Knowledge;
};
const Context = createContext<Services | null>(null);
export function ServicesProvider({ services, children }: { services: Services; children: ReactNode }) {
  return <Context.Provider value={services}>{children}</Context.Provider>;
}
export function useServices(): Services {
  const services = useContext(Context);
  if (!services) throw new Error('ServicesProvider is missing.');
  return services;
}
