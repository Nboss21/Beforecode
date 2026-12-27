export const keys = {
  me: ['me'] as const,
  projects: (filters: Record<string, string>) => ['projects', filters] as const,
  project: (id: string) => ['project', id] as const,
  similarity: (id: string) => ['similarity', id] as const,
};
