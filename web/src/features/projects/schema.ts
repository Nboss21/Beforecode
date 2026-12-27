import { z } from 'zod';
import en from '../../i18n/en.json';
import { categories, visibilities } from './types';

const t = en.projects;
const text = z.string().min(1, t.required);
const tags = z.array(z.string()).min(1, t.tagError);

export const projectSchema = z.object({
  title: z.string().min(5, t.titleError).max(150, t.titleError),
  abstract: text.max(5000, t.abstractLong),
  category: z.enum(categories, t.required),
  keywords: tags,
  problem_statement: text,
  objectives: text,
  description: z.string().optional(),
  technologies: tags,
  academic_year: z.number(t.yearError).int(t.yearError),
  visibility: z.enum(visibilities, t.required),
});
export type ProjectInput = z.infer<typeof projectSchema>;
export type FieldName = keyof ProjectInput;
export const steps: FieldName[][] = [
  ['title', 'abstract', 'category', 'keywords'],
  ['problem_statement', 'objectives', 'description'],
  ['technologies', 'academic_year', 'visibility'],
];
