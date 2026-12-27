import { beforeEach, describe, expect, it } from 'vitest';
import { addUser, load, save, SEED_EMAIL, startSession } from '../mocks/db';

const SUPERVISOR = 'b@test.example';
const OTHER = 'other@astu.example';
const CONTRIBUTOR = 'contrib@astu.example';
const OUTSIDE = 'a@test.example';

async function call(method: string, path: string, token?: string, body?: object) {
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  return { status: res.status, text, data: text ? JSON.parse(text) : {} };
}
const secret = { problem_statement: 'SECRET-PROBLEM', objectives: 'SECRET-GOAL', keywords: ['secretword'], technologies: ['SecretTech'], category: 'research', academic_year: 2026 };
const make = (id: string, visibility?: string) => ({ id, owner: SEED_EMAIL, supervisor: SUPERVISOR, contributors: [CONTRIBUTOR], title: `T ${id}`, abstract: 'open text', state: 'proposed', visibility, ...secret });
const all = ['private', 'team', 'public', 'internal', 'unset'];

beforeEach(async () => {
  for (const email of [OTHER, CONTRIBUTOR]) await addUser(email, 'river-stone-42x', true);
  const db = await load();
  db.projects = [make('private', 'private'), make('team', 'team_supervisor'), make('public', 'public_abstract'), make('internal', 'astu_internal'), make('unset')];
  db.reports = { private: { readyAt: 0, statements: {} }, public: { readyAt: 0, statements: {} }, internal: { readyAt: 0, statements: {} } };
  save(db);
});

const listed = async (token: string, query = '') => {
  const { data } = await call('GET', `/projects${query}`, token);
  return { ids: data.items.map((p: { id: string }) => p.id).sort(), total: data.total };
};

describe('visibility', () => {
  it.each([SEED_EMAIL, CONTRIBUTOR, SUPERVISOR])('shows everything to %s', async (email) => {
    const token = await startSession(email);
    expect((await listed(token)).total).toBe(all.length);
    expect((await call('GET', '/projects/private', token)).data.problem_statement).toBe('SECRET-PROBLEM');
  });

  it('hides restricted projects from others and leaves them out of totals', async () => {
    const token = await startSession(OTHER);
    expect(await listed(token)).toEqual({ ids: ['internal', 'public'], total: 2 });
    for (const id of ['private', 'team', 'unset']) expect((await call('GET', `/projects/${id}`, token)).status).toBe(404);
  });

  it.each(['public', 'internal'])('returns only abstract-level fields of a %s project', async (id) => {
    const token = await startSession(OTHER);
    const { data, text } = await call('GET', `/projects/${id}`, token);
    expect(Object.keys(data).sort()).toEqual(['abstract', 'allowed_actions', 'id', 'state', 'title', 'visibility']);
    expect(text + (await call('GET', '/projects', token)).text).not.toMatch(/secret/i);
  });

  it.each(['?q=secretword', '?technology=SecretTech', '?category=research', '?year=2026'])('does not let %s probe hidden fields', async (query) => {
    expect((await listed(await startSession(OTHER), query)).total).toBe(0);
  });

  it('requires a session to read', async () => {
    expect((await call('GET', '/projects')).status).toBe(401);
    expect((await call('GET', '/projects/public')).status).toBe(401);
  });

  it('labels owner, contributor and supervisor separately', async () => {
    const { data } = await call('GET', '/projects/private', await startSession(SUPERVISOR));
    expect(data.members).toEqual([{ project_role: 'owner' }, { project_role: 'contributor' }, { project_role: 'supervisor' }]);
  });
});

describe('role matrix', () => {
  // [who, email, private, astu_internal, public_abstract, edit, invite, run, read report, statement]
  it.each([
    ['owner', SEED_EMAIL, 200, 200, 200, 200, 201, 202, 200, 200],
    ['contributor', CONTRIBUTOR, 200, 200, 200, 403, 403, 403, 200, 403],
    ['supervisor', SUPERVISOR, 200, 200, 200, 403, 403, 403, 403, 403],
    ['affiliated non-member', OTHER, 404, 200, 200, 403, 403, 403, 403, 403],
    ['external non-member', OUTSIDE, 404, 404, 200, 403, 403, 403, 403, 403],
    ['anonymous', undefined, 401, 401, 401, 401, 401, 401, 401, 401],
  ])('%s', async (_who, email, priv, internal, pub, edit, invite, run, read, statement) => {
    const token = email ? await startSession(email) : undefined;
    const results = [
      await call('GET', '/projects/private', token), await call('GET', '/projects/internal', token), await call('GET', '/projects/public', token),
      await call('PATCH', '/projects/public', token, { title: 'n' }), await call('POST', '/projects/public/invitations', token, { email: 'z@astu.example' }),
      await call('POST', '/projects/public/similarity', token),
    ];
    const db = await load();
    db.reports.public.readyAt = 0;
    save(db);
    results.push(await call('GET', '/projects/public/similarity', token), await call('PUT', '/similarity/matches/public~m1/statement', token, { text: 't' }));
    expect(results.map((r) => r.status)).toEqual([priv, internal, pub, edit, invite, run, read, statement]);
  });

  it('lets only affiliated users register projects', async () => {
    const before = (await load()).projects.length;
    expect((await call('POST', '/projects', await startSession(OUTSIDE), { title: 'x' })).status).toBe(403);
    expect((await load()).projects.length).toBe(before);
    expect((await call('POST', '/projects', await startSession(OTHER), { title: 'x' })).status).toBe(201);
  });

  it('refuses to invite an existing member', async () => {
    const token = await startSession(SEED_EMAIL);
    for (const email of [SEED_EMAIL, CONTRIBUTOR]) expect((await call('POST', '/projects/public/invitations', token, { email })).status).toBe(409);
    expect((await load()).invitations).toBeUndefined();
  });

  it('sets affiliation from the domain at verification, ignoring the client', async () => {
    for (const email of ['new@astu.edu.et', 'new@gmail.example']) {
      await call('POST', '/auth/register', undefined, { email, password: 'test-test-test', affiliated: true });
      await call('POST', '/auth/verify-email', undefined, { token: `mock-verify:${email}` });
    }
    const { users } = await load();
    expect(users.filter((u) => u.email.startsWith('new@')).map((u) => u.affiliated)).toEqual([true, false]);
  });

  it('derives affiliation for users saved before it existed', async () => {
    const db = await load();
    db.users.forEach((u) => { delete u.affiliated; });
    save(db);
    const { users } = await load();
    expect(users.find((u) => u.email === SEED_EMAIL)?.affiliated).toBe(true);
    expect(users.find((u) => u.email === OUTSIDE)?.affiliated).toBe(false);
  });
});

describe('similarity authorization', () => {
  const requests = (id: string) => [
    ['GET', `/projects/${id}/similarity`], ['POST', `/projects/${id}/similarity`], ['PUT', `/similarity/matches/${id}~m1/statement`],
  ] as const;

  it.each([
    ['nobody', undefined, 'public', 401], ['a stranger', OTHER, 'public', 403], ['a stranger', OTHER, 'private', 404],
    ['the supervisor', SUPERVISOR, 'private', 403],
  ])('refuses %s (%s) on a %s project with %i and changes nothing', async (_who, email, id, status) => {
    const token = email ? await startSession(email) : undefined;
    const before = (await load()).reports;
    for (const [method, path] of requests(id)) {
      expect((await call(method, path, token, method === 'PUT' ? { text: 'intruder' } : undefined)).status).toBe(status);
    }
    expect((await load()).reports).toEqual(before);
  });

  it('keeps each statement inside its own project', async () => {
    const token = await startSession(SEED_EMAIL);
    expect((await call('PUT', '/similarity/matches/public~m1/statement', token, { text: 'only public' })).status).toBe(200);
    const read = async (id: string) => (await call('GET', `/projects/${id}/similarity`, token)).data.matches[0];
    expect(await read('public')).toMatchObject({ id: 'public~m1', statement: 'only public' });
    expect(await read('internal')).toMatchObject({ id: 'internal~m1', statement: null });
  });

  it('rejects an empty, overlong or unknown statement without saving', async () => {
    const token = await startSession(SEED_EMAIL);
    const before = (await load()).reports;
    for (const text of ['  ', 'x'.repeat(2001)]) expect((await call('PUT', '/similarity/matches/public~m1/statement', token, { text })).status).toBe(400);
    expect((await call('PUT', '/similarity/matches/public~nope/statement', token, { text: 'x' })).status).toBe(404);
    expect((await load()).reports).toEqual(before);
  });
});

describe('invitations', () => {
  const invite = (token: string | undefined, email: string, id = 'public') => call('POST', `/projects/${id}/invitations`, token, { email });

  it('remembers invitations in saved mock data, per project', async () => {
    const token = await startSession(SEED_EMAIL);
    expect((await invite(token, 'New@test.example')).status).toBe(201);
    expect((await load()).invitations).toMatchObject([{ projectId: 'public', email: 'new@test.example', status: 'pending' }]);
    expect((await invite(token, 'new@test.example')).status).toBe(409);
    expect((await invite(token, 'new@test.example', 'internal')).status).toBe(201);
  });

  it('records nothing for a refused request', async () => {
    const stranger = await startSession(OTHER);
    expect((await invite(stranger, 'x@test.example')).status).toBe(403);
    expect((await invite(stranger, 'x@test.example', 'private')).status).toBe(404);
    expect((await invite(undefined, 'x@test.example')).status).toBe(401);
    expect((await load()).invitations).toBeUndefined();
  });
});
