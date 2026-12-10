import type { Agent, Execution, ExecutionOptions, KnowledgeResult, MCPServer, Model, Project, SsoProvider, WorkflowEvent } from '@/domain/types';

export type LoginStep = 'password' | 'activation' | 'initial_administrator';

export interface ControlPlane {
  identify(email: string): Promise<LoginStep>;
  initialAdministrator(email: string, password: string): Promise<void>;
  login(email: string, password: string): Promise<'authenticated' | 'password_change_required'>;
  changePassword(currentPassword: string, newPassword: string): Promise<void>;
  activate(token: string, password: string, email: string): Promise<void>;
  ssoProviders(): Promise<SsoProvider[]>;
  canChangePassword(): Promise<boolean>;
  logout(): Promise<void>;
  session(): Promise<boolean>;
  health(): Promise<boolean>;
  listExecutions(): Promise<Execution[]>;
  execution(id: string): Promise<Execution>;
  listAgents(): Promise<Agent[]>;
  listModels(): Promise<Model[]>;
  listMCPServers(): Promise<MCPServer[]>;
  listAccessibleProjects(): Promise<Project[]>;
  assignModel(agentId: string, modelId: string): Promise<void>;
  searchKnowledge(query: string): Promise<KnowledgeResult[]>;
  start(ticket: string, options: ExecutionOptions, onEvent: (event: WorkflowEvent) => void): Promise<void>;
  approve(id: string, approved: boolean, feedback: string | null, onEvent: (event: WorkflowEvent) => void): Promise<void>;
  observe(id: string, after: number, onEvent: (event: WorkflowEvent) => void): Promise<void>;
}

export class MobileControlPlane {
  constructor(private readonly api: ControlPlane) {}

  identify(email: string) {
    if (!email.trim()) throw new Error('Introduce un correo.');
    return this.api.identify(email.trim());
  }
  initialAdministrator(email: string, password: string) {
    if (!email.trim() || !password) throw new Error('Introduce correo y contraseña.');
    return this.api.initialAdministrator(email.trim(), password);
  }
  login(email: string, password: string) {
    if (!email.trim() || !password) throw new Error('Introduce correo y contraseña.');
    return this.api.login(email.trim(), password);
  }
  changePassword(currentPassword: string, newPassword: string) {
    if (!currentPassword || !newPassword) throw new Error('Introduce las dos contraseñas.');
    return this.api.changePassword(currentPassword, newPassword);
  }
  activate(token: string, password: string, email: string) {
    if (!token || !password || !email.trim()) throw new Error('Introduce correo, código y contraseña.');
    return this.api.activate(token, password, email.trim());
  }
  ssoProviders() { return this.api.ssoProviders(); }
  canChangePassword() { return this.api.canChangePassword(); }
  logout() { return this.api.logout(); }
  session() { return this.api.session(); }
  health() { return this.api.health(); }
  listExecutions() { return this.api.listExecutions(); }
  execution(id: string) { return this.api.execution(id); }
  listAgents() { return this.api.listAgents(); }
  listModels() { return this.api.listModels(); }
  listMCPServers() { return this.api.listMCPServers(); }
  listAccessibleProjects() { return this.api.listAccessibleProjects(); }
  searchKnowledge(query: string) {
    if (!query.trim()) throw new Error('Introduce una consulta.');
    return this.api.searchKnowledge(query.trim());
  }
  assignModel(agentId: string, modelId: string) {
    if (!agentId || !modelId) throw new Error('Selecciona un agente y un modelo.');
    return this.api.assignModel(agentId, modelId);
  }
  start(ticket: string, options: ExecutionOptions, onEvent: (event: WorkflowEvent) => void) {
    if (!ticket.trim() || ticket.length > 50000) throw new Error('Introduce un ticket de hasta 50000 caracteres.');
    return this.api.start(ticket.trim(), options, onEvent);
  }
  approve(id: string, approved: boolean, feedback: string, onEvent: (event: WorkflowEvent) => void) {
    if (!approved && !feedback.trim()) throw new Error('Introduce el feedback para solicitar cambios.');
    if (feedback.length > 10000) throw new Error('El feedback supera los 10000 caracteres.');
    return this.api.approve(id, approved, feedback.trim() || null, onEvent);
  }
  observe(id: string, after: number, onEvent: (event: WorkflowEvent) => void) {
    if (!id || !Number.isSafeInteger(after) || after < 0) throw new Error('Cursor de ejecución inválido.');
    return this.api.observe(id, after, onEvent);
  }
}
