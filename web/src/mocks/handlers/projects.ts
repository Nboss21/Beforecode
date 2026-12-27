import { http, HttpResponse } from 'msw';
import { authorize, canView, fail, isMember, isOwner, view, viewerOf } from '../access';
import { invitationsOf, load, newInvitation, save, type MockProject } from '../db';

// MOCK ONLY: response shapes are temporary until openapi.yaml exists.
// Only these fields are accepted from a client, so ownership can never be set or changed.
const editable = ['title', 'abstract', 'problem_statement', 'objectives', 'description', 'keywords', 'technologies', 'visibility'];
const creatable = [...editable, 'category', 'academic_year'];
const pick = (body: Record<string, unknown>, names: string[]) =>
  Object.fromEntries(Object.entries(body).filter(([name]) => names.includes(name)));

export const projectHandlers = [
  http.get('/api/v1/projects', async ({ request }) => {
    const db = await load();
    const viewer = viewerOf(db, request);
    if (!viewer) return fail(401);
    const query = new URL(request.url).searchParams;
    const has = (value: unknown, part: string | null) => !part || JSON.stringify(value ?? '').toLowerCase().includes(part.toLowerCase());
    // Filter the redacted view, so a search cannot probe fields the user may not read.
    const visible: Record<string, unknown>[] = db.projects.filter((p) => canView(p, viewer)).map((p) => view(p, viewer));
    const found = visible.filter((p) =>
      has([p.title, p.abstract, p.keywords], query.get('q')) && has(p.technologies, query.get('technology'))
      && ['state', 'category'].every((k) => !query.get(k) || p[k] === query.get(k))
      && (!query.get('year') || String(p.academic_year) === query.get('year')));
    found.reverse();
    if (query.get('sort') === 'title') found.sort((a, b) => String(a.title).localeCompare(String(b.title)));
    const page = Number(query.get('page')) || 1;
    return HttpResponse.json({ items: found.slice((page - 1) * 20, page * 20), page, page_size: 20, total: found.length });
  }),
  http.post<never, Record<string, unknown>>('/api/v1/projects', async ({ request }) => {
    const db = await load();
    const viewer = viewerOf(db, request);
    if (!viewer) return fail(401);
    if (!viewer.affiliated) return fail(403);
    const body = pick(await request.json(), creatable);
    const project: MockProject = { ...body, id: crypto.randomUUID(), owner: viewer.email, state: 'proposed' };
    db.projects.push(project);
    save(db);
    return HttpResponse.json(view(project, viewer), { status: 201 });
  }),
  http.get('/api/v1/projects/:id', async ({ params, request }) => {
    const auth = await authorize(params.id, request);
    return auth.denied ?? HttpResponse.json(view(auth.project, auth.viewer));
  }),
  http.patch<{ id: string }, Record<string, unknown>>('/api/v1/projects/:id', async ({ params, request }) => {
    const auth = await authorize(params.id, request);
    if (auth.denied) return auth.denied;
    const { db, viewer, email, project } = auth;
    if (!isOwner(project, email)) return fail(403);
    Object.assign(project, pick(await request.json(), editable));
    save(db);
    return HttpResponse.json(view(project, viewer));
  }),
  http.post<{ id: string }, { email: string }>('/api/v1/projects/:id/invitations', async ({ params, request }) => {
    const auth = await authorize(params.id, request);
    if (auth.denied) return auth.denied;
    const { db, email, project } = auth;
    if (!isOwner(project, email)) return fail(403);
    const invitee = (await request.json()).email.trim().toLowerCase();
    if (isMember(project, invitee) || project.supervisor === invitee) return fail(409);
    const same = (other: { projectId: string; email: string }) => other.projectId === project.id && other.email === invitee;
    const invitations = invitationsOf(db);
    if (invitations.some((other) => same(other) && other.status === 'pending' && other.expiresAt > Date.now())) return fail(409);
    // An expired, revoked or used invitation is replaced.
    db.invitations = [...invitations.filter((other) => !same(other)), newInvitation(project.id, invitee)];
    save(db);
    return new HttpResponse(null, { status: 201 });
  }),
];
