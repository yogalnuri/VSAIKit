export const DEFAULT_RAG_URL = 'http://localhost:8765';

export interface RagDefinition {
  id: string;
  name: string;
  description: string;
  base_url: string;
  embedding_model: string;
  project_count: number;
  project_ids: string[];
}

export interface RagDefinitionInput {
  name: string;
  description: string;
  base_url: string;
}
