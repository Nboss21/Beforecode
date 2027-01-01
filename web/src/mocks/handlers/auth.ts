import { http, HttpResponse } from 'msw';
import { addUser, hash, isAffiliatedEmail, load, save, sessionEmail, startSession } from '../db';

// MOCK ONLY: imitates documented statuses. It is not the real backend or its contract.
const fail = (status: number, fields?: Record<string, string>) =>
  HttpResponse.json({ code: 'MOCK', message: 'Mock error', correlation_id: 'mock', fields }, { status });
const empty = (status: number) => new HttpResponse(null, { status });
/** There is no mail server: open /verify?token=mock-verify:<email> instead. */
const PREFIX = 'mock-verify:';

export const authHandlers = [
  http.post<never, { email: string; password: string }>('/api/v1/auth/register', async ({ request }) => {
    const { email, password } = await request.json();
    if (password.length < 10) return fail(400, { password: 'Use at least 10 characters' });
    await addUser(email, password);
    return empty(201);
  }),
  http.post<never, { token: string }>('/api/v1/auth/verify-email', async ({ request }) => {
    const { token } = await request.json();
    const db = await load();
    const user = db.users.find((u) => PREFIX + u.email === token);
    if (!user || user.verified) return fail(400);
    user.verified = true;
    user.affiliated = isAffiliatedEmail(user.email);
    save(db);
    return empty(200);
  }),
  http.post('/api/v1/auth/resend-verification', () => empty(202)),
  http.post<never, { email: string; password: string }>('/api/v1/auth/login', async ({ request }) => {
    const { email, password } = await request.json();
    const user = (await load()).users.find((u) => u.email === email.trim().toLowerCase());
    // Unknown, wrong and unverified all look alike: no error codes are documented.
    if (!user || !user.verified || user.passwordHash !== await hash(password)) return fail(401);
    return HttpResponse.json({ access_token: await startSession(user.email) });
  }),
  http.post('/api/v1/auth/refresh', async () => {
    const { session } = await load();
    return session ? HttpResponse.json({ access_token: session.token }) : empty(401);
  }),
  http.post('/api/v1/auth/logout', async () => {
    const db = await load();
    db.session = null;
    save(db);
    return empty(204);
  }),
  http.get('/api/v1/me', async ({ request }) => {
    const db = await load();
    const email = sessionEmail(db, request);
    if (!email) return fail(401);
    return HttpResponse.json({ roles: [db.users.find((u) => u.email === email)?.supervisorRole ? 'supervisor' : 'student'] });
  }),
];
