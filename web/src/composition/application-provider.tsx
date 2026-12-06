'use client';

import type { ReactNode } from 'react';
import { ServicesProvider } from '@/components/services-context';
import { AgentConfiguration, AgentHistory } from '@/application/agents';
import { ProjectConfiguration } from '@/application/projects';
import { PromptConfiguration } from '@/application/prompts';
import { SkillConfiguration } from '@/application/skills';
import { Knowledge } from '@/application/knowledge';
import { agentRepository, agentHistoryRepository } from '@/infrastructure/agent-repository';
import { projectRepository } from '@/infrastructure/project-repository';
import { promptRepository } from '@/infrastructure/prompt-repository';
import { skillRepository } from '@/infrastructure/skill-repository';
import { configurationHttp } from '@/infrastructure/configuration-repository';
import { authenticationHttp } from '@/infrastructure/authentication-http';
import { playgroundHttp } from '@/infrastructure/playground-http';

const services = {
  configuration: configurationHttp, authentication: authenticationHttp, playground: playgroundHttp,
  agentConfiguration: new AgentConfiguration(agentRepository), agentHistory: new AgentHistory(agentHistoryRepository),
  projectConfiguration: new ProjectConfiguration(projectRepository), promptConfiguration: new PromptConfiguration(promptRepository),
  skillConfiguration: new SkillConfiguration(skillRepository),
  knowledge: new Knowledge(configurationHttp),
};
export function ApplicationProvider({ children }: { children: ReactNode }) {
  return <ServicesProvider services={services}>{children}</ServicesProvider>;
}
