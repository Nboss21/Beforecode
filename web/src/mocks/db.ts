/**
 * DEVELOPMENT AND TESTS ONLY. A fake server kept in localStorage.
 * Only `app/main.tsx` (behind `import.meta.env.DEV`) and tests may import mocks.
 */
export interface MockUser { email: string; passwordHash: string; verified: boolean; affiliated?: boolean; supervisorRole?: boolean }
export interface MockProject {
  id: string;
  /** The single owner (`project_members.project_role = 'owner'`). */
  owner: string;
  /** Members with `project_role = 'contributor'`. */
  contributors?: string[];
  /** `projects.supervisor_id`: an assignment, not a membership. */
  supervisor?: string;
  [field: string]: unknown;
}
export interface MockInvitation {
  projectId: string;
  email: string;
  id: string;
  status: 'pending' | 'accepted' | 'declined';
  expiresAt: number;
}
export interface MockReport { readyAt: number; statements: Record<string, string> }
export interface Db {
  users: MockUser[];
  session: { email: string; token: string } | null;
  projects: MockProject[];
  reports: Record<string, MockReport>;
  invitations?: (MockInvitation | string)[];
}

export const SEED_EMAIL = 'student@astu.example';
export const SEED_PASSWORD = 'Mock-Password-1';
const KEY = 'msw-db';

export function newInvitation(projectId: string, email: string): MockInvitation {
  // Seven days is the Backend Specification's proposed lifetime.
  return { projectId, email, status: 'pending', id: crypto.randomUUID(), expiresAt: Date.now() + 7 * 86_400_000 };
}
export const invitationsOf = (db: Db): MockInvitation[] =>
  (db.invitations ?? []).filter((i): i is MockInvitation => typeof i !== 'string');

/**
 * MOCK stand-in for ALLOWED_EMAIL_DOMAINS. The real ASTU domain is unconfirmed:
 * `astu.edu.et` comes from the wireframe, `astu.example` is for development and tests.
 */
const AFFILIATED_DOMAINS = ['astu.edu.et', 'astu.example'];
export const isAffiliatedEmail = (email: string) => AFFILIATED_DOMAINS.includes(email.split('@')[1] ?? '');

const demo: MockProject = {
  id: 'demo', owner: SEED_EMAIL, title: 'Smart Library Seating', state: 'proposed', category: 'web_mobile', academic_year: 2026,
  technologies: ['React', 'PostgreSQL'], abstract: 'Find a free library seat.', visibility: 'astu_internal', keywords: ['library'],
  problem_statement: 'Seats are hard to find.', objectives: 'Show free seats.',
};

export async function hash(text: string): Promise<string> {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');
}

export async function load(): Promise<Db> {
  const saved = localStorage.getItem(KEY);
  if (saved) {
    const db: Db = JSON.parse(saved);
    // Older saved data used a wildcard owner. Reassign it and keep everything else.
    const wildcard = db.projects.filter((p) => p.owner === '*');
    wildcard.forEach((p) => { p.owner = SEED_EMAIL; });
    // Older saved users have no affiliation yet.
    const unset = db.users.filter((u) => u.verified && u.affiliated === undefined);
    unset.forEach((u) => { u.affiliated = isAffiliatedEmail(u.email); });
    const old = db.invitations?.some((i) => typeof i === 'string' || 'token' in i);
    db.invitations = db.invitations?.map((i) => {
      if (typeof i !== 'string') {
        // Invitations saved by the previous version used `token` as the identifier.
        const { token, ...rest }: MockInvitation & { token?: string } = i;
        return { ...rest, id: rest.id ?? token ?? crypto.randomUUID() };
      }
      const at = i.indexOf(':');
      return newInvitation(i.slice(0, at), i.slice(at + 1));
    });
    if (wildcard.length || unset.length || old) save(db);
    return db;
  }
  const db: Db = {
    users: [{ email: SEED_EMAIL, passwordHash: await hash(SEED_PASSWORD), verified: true, affiliated: true }],
    session: null, projects: [demo], reports: { demo: { readyAt: 0, statements: {} } },
  };
  save(db);
  return db;
}

export const save = (db: Db) => localStorage.setItem(KEY, JSON.stringify(db));

/** The signed-in email, only if the request carries the current session's token. */
export function sessionEmail(db: Db, request: Request): string | null {
  const { session } = db;
  return session && request.headers.get('Authorization') === `Bearer ${session.token}` ? session.email : null;
}

export async function addUser(email: string, password: string, verified = false) {
  const db = await load();
  const address = email.trim().toLowerCase();
  // A duplicate is silently ignored, so an existing password is never replaced.
  if (db.users.some((u) => u.email === address)) return;
  // Affiliation is decided at verification, never taken from the client.
  db.users.push({ email: address, passwordHash: await hash(password), verified, affiliated: verified ? isAffiliatedEmail(address) : undefined });
  save(db);
}

export async function startSession(email: string): Promise<string> {
  const db = await load();
  db.session = { email, token: crypto.randomUUID() };
  save(db);
  return db.session.token;
}
