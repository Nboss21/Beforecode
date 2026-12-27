/** TEMPORARY: inferred from documented columns. Replace with generated OpenAPI types. */
export const states = ['proposed', 'ongoing', 'completed', 'archived'] as const;
export const categories = ['web_mobile', 'ai_ml', 'embedded_iot', 'research'] as const;
export const visibilities = ['private', 'team_supervisor', 'astu_internal', 'public_abstract'] as const;

export interface ProjectSummary {
  id: string; title: string; state: (typeof states)[number];
  category?: (typeof categories)[number]; academic_year?: number; technologies?: string[];
}
export interface ProjectPage { items: ProjectSummary[]; page: number; page_size: number; total: number }
export interface Project extends ProjectSummary {
  abstract?: string; problem_statement?: string; objectives?: string; description?: string;
  keywords?: string[]; visibility?: (typeof visibilities)[number];
  members?: { full_name?: string; project_role: 'owner' | 'contributor' | 'supervisor' }[];
  allowed_actions: string[];
}
