export interface RagDefinition {
  id: string;
  name: string;
  description: string;
  base_url: string;
  embedding_model: string;
  project_count: number;
}

export interface RagDefinitionInput {
  name: string;
  description: string;
  base_url: string;
}
