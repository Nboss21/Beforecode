import { beforeEach, describe, expect, it } from 'vitest';
import { addUser, load, save, SEED_EMAIL, startSession } from '../mocks/db';

const OTHER = 'other@astu.example';
async function call(method: string, path: string, token?: string, body?: object) {
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data: { id?: string; title?: string; members?: unknown[]; allowed_actions?: string[] } = text ? JSON.parse(text) : {};
  return { status: res.status, data };
}
const stored = async (id = 'demo') => (await load()).projects.find((p) => p.id === id);
const invite = (token?: string, id = 'demo', email = 'guest@test.example') => call('POST', `/projects/${id}/invitations`, token, { email });
const edit = (token?: string, body: object = { title: 'Changed title' }, id = 'demo') => call('PATCH', `/projects/${id}`, token, body);

describe('mock project authorization', () => {
  beforeEach(async () => { await addUser(OTHER, 'river-stone-42x', true); });

  it('lets the owner edit and invite, and rejects a duplicate invitation', async () => {
    const token = await startSession(SEED_EMAIL);
    expect((await edit(token)).status).toBe(200);
    expect((await stored())?.title).toBe('Changed title');
    expect((await invite(token, 'demo', 'once@test.example')).status).toBe(201);
    expect((await invite(token, 'demo', 'once@test.example')).status).toBe(409);
  });

  it('refuses a non-owner with 403 and changes nothing', async () => {
    const token = await startSession(OTHER);
    const before = await stored();
    expect((await edit(token)).status).toBe(403);
    expect((await invite(token)).status).toBe(403);
    expect(await stored()).toEqual(before);
  });

  it.each([undefined, 'forged-token'])('refuses token %s with 401', async (token) => {
    await startSession(SEED_EMAIL);
    const before = await load();
    expect((await edit(token)).status).toBe(401);
    expect((await invite(token)).status).toBe(401);
    expect((await call('POST', '/projects', token, { title: 'No owner' })).status).toBe(401);
    expect((await load()).projects).toEqual(before.projects);
  });

  it('returns 404 for a missing project', async () => {
    const token = await startSession(SEED_EMAIL);
    expect((await edit(token, { title: 'x' }, 'missing')).status).toBe(404);
    expect((await invite(token, 'missing')).status).toBe(404);
    expect((await call('GET', '/projects/missing', token)).status).toBe(404);
  });

  it('takes ownership from the session, never from the request', async () => {
    const token = await startSession(OTHER);
    const forged = { owner: SEED_EMAIL, supervisor: 'b@test.example', id: 'demo', state: 'completed' };
    const { data } = await call('POST', '/projects', token, { title: 'Mine', ...forged });
    expect(data.id).not.toBe('demo');
    expect(await stored(data.id)).toMatchObject({ owner: OTHER, state: 'proposed' });
    expect((await stored(data.id))?.supervisor).toBeUndefined();
    expect((await edit(token, { title: 'Still mine', ...forged }, data.id)).status).toBe(200);
    expect(await stored(data.id)).toMatchObject({ id: data.id, owner: OTHER, title: 'Still mine', state: 'proposed' });
  });

  it('gives other users no actions, and visitors nothing, on the demo or a public abstract', async () => {
    const db = await load();
    db.projects.push({ id: 'public', owner: SEED_EMAIL, title: 'Open', visibility: 'public_abstract' });
    save(db);
    const token = await startSession(OTHER);
    for (const id of ['demo', 'public']) {
      const { status, data } = await call('GET', `/projects/${id}`, token);
      expect(status).toBe(200);
      expect(data.allowed_actions).toEqual([]);
      expect(data.members).toBeUndefined();
      expect((await call('GET', `/projects/${id}`)).status).toBe(401);
    }
    expect((await edit(token, { title: 'x' }, 'public')).status).toBe(403);
  });

  it('gives an assigned supervisor no edit, invite or similarity rights', async () => {
    const db = await load();
    db.projects[0].supervisor = OTHER;
    save(db);
    const token = await startSession(OTHER);
    expect((await call('GET', '/projects/demo', token)).data.allowed_actions).toEqual([]);
    expect((await edit(token)).status).toBe(403);
    expect((await invite(token)).status).toBe(403);
  });

  it('migrates a saved wildcard owner without losing data', async () => {
    const db = await load();
    db.projects[0].owner = '*';
    db.projects[0].title = 'My saved title';
    save(db);
    expect(await stored()).toMatchObject({ owner: SEED_EMAIL, title: 'My saved title' });
  });
});
