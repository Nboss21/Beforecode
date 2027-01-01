import { http, HttpResponse } from 'msw';
import { authorize, fail, isMember, isOwner } from '../access';
import { save } from '../db';

// MOCK ONLY: invented sample data in the documented response shape.
export const sampleAssessment = {
  status: 'done',
  matches: [{
    id: 'm1', project: { id: 'p2', title: 'Library Seat Finder' }, score: 0.82, high_overlap: true,
    fields: { title: 0.79, problem: 0.86, objectives: 0.71 },
    pairs: [{ yours: 'Find a free seat quickly.', theirs: 'Locate empty library seats.', score: 0.91 }],
    statement: null,
  }],
  hidden: { count: 1, band: 'high' },
};

/** Owner starts and writes statements; project members read. */
async function allowed(id: unknown, request: Request, rule: typeof isOwner) {
  const auth = await authorize(id, request);
  if (auth.denied) return auth;
  return rule(auth.project, auth.email) ? auth : { denied: fail(403) };
}

export const similarityHandlers = [
  http.get('/api/v1/projects/:id/similarity', async ({ params, request }) => {
    const auth = await allowed(params.id, request, isMember);
    if (auth.denied) return auth.denied;
    const report = auth.db.reports[auth.project.id];
    if (!report) return fail(404);
    if (Date.now() < report.readyAt) return HttpResponse.json({ status: 'running' });
    // Match ids carry their project, so a statement can never reach another report.
    const matches = sampleAssessment.matches.map((m) => {
      const id = `${auth.project.id}~${m.id}`;
      return { ...m, id, statement: report.statements[id] ?? null };
    });
    return HttpResponse.json({ ...sampleAssessment, matches });
  }),
  http.post('/api/v1/projects/:id/similarity', async ({ params, request }) => {
    const auth = await allowed(params.id, request, isOwner);
    if (auth.denied) return auth.denied;
    const { db, project } = auth;
    db.reports[project.id] = { readyAt: Date.now() + 4000, statements: db.reports[project.id]?.statements ?? {} };
    save(db);
    return HttpResponse.json({ id: 'a1', status: 'queued' }, { status: 202 });
  }),
  http.put<{ id: string }, { text: string }>('/api/v1/similarity/matches/:id/statement', async ({ params, request }) => {
    const [projectId, matchId] = params.id.split('~');
    const auth = await allowed(projectId, request, isOwner);
    if (auth.denied) return auth.denied;
    const report = auth.db.reports[auth.project.id];
    if (!report || !sampleAssessment.matches.some((m) => m.id === matchId)) return fail(404);
    const { text } = await request.json();
    if (typeof text !== 'string' || !text.trim() || text.length > 2000) return fail(400);
    report.statements[params.id] = text;
    save(auth.db);
    return new HttpResponse(null, { status: 200 });
  }),
];
