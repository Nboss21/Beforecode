/** MOCK ONLY: one place for who may see and change what. */
import { HttpResponse } from 'msw';
import { load, sessionEmail, type MockProject } from './db';

export const fail = (status: number) => HttpResponse.json({ code: 'MOCK', message: 'Mock error', correlation_id: 'mock' }, { status });

type Role = 'owner' | 'contributor' | null;
export function roleOf(p: MockProject, email: string): Role {
  if (p.owner === email) return 'owner';
  return p.contributors?.includes(email) ? 'contributor' : null;
}
export interface Viewer { email: string; affiliated: boolean }

export const isOwner = (p: MockProject, email: string) => roleOf(p, email) === 'owner';
export const isMember = (p: MockProject, email: string) => roleOf(p, email) !== null;
/** Members and the assigned supervisor see the whole project. */
const seesAll = (p: MockProject, email: string) => isMember(p, email) || p.supervisor === email;

// Private, team_supervisor and unknown values give non-members nothing.
export const canView = (p: MockProject, { email, affiliated }: Viewer) =>
  seesAll(p, email) || p.visibility === 'public_abstract' || (p.visibility === 'astu_internal' && affiliated);

/** Edit, invite and similarity runs belong to the owner alone. */
export function view(p: MockProject, { email }: Viewer) {
  const allowed_actions = isOwner(p, email) ? ['edit', 'invite', 'check_similarity'] : [];
  if (!seesAll(p, email)) {
    const { id, title, abstract, state, visibility } = p;
    return { id, title, abstract, state, visibility, allowed_actions };
  }
  const { owner, contributors = [], supervisor, ...fields } = p;
  const members = [
    { project_role: 'owner' },
    ...contributors.filter((c) => c !== owner).map(() => ({ project_role: 'contributor' })),
    ...(supervisor && supervisor !== owner ? [{ project_role: 'supervisor' }] : []),
  ];
  return { ...fields, members, allowed_actions };
}

export function viewerOf(db: Awaited<ReturnType<typeof load>>, request: Request): Viewer | null {
  const email = sessionEmail(db, request);
  if (!email) return null;
  return { email, affiliated: Boolean(db.users.find((u) => u.email === email)?.affiliated) };
}

/** 401 without a session; 404 when missing or not visible, so existence is not revealed. */
export async function authorize(id: unknown, request: Request) {
  const db = await load();
  const viewer = viewerOf(db, request);
  if (!viewer) return { denied: fail(401) };
  const project = db.projects.find((p) => p.id === id);
  if (!project || !canView(project, viewer)) return { denied: fail(404) };
  return { db, viewer, email: viewer.email, project };
}
