import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { expect, it } from 'vitest';
import { api } from '../api/client';
import { routes } from '../app/router';
import { AuthProvider } from '../features/auth/AuthContext';
import { SEED_EMAIL, startSession } from '../mocks/db';
import en from '../i18n/en.json';
import { server } from './server';

const problem = { code: 'MOCK', message: 'm', correlation_id: 'c' };
const signedIn = () => startSession(SEED_EMAIL);
function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><RouterProvider router={router} /></AuthProvider></QueryClientProvider>);
  return { router, user: userEvent.setup() };
}
async function signIn(user: ReturnType<typeof userEvent.setup>, email: string) {
  await user.type(await screen.findByLabelText(en.auth.email), email);
  await user.type(screen.getByLabelText(en.auth.password), 'river-stone-42x{Enter}');
  await screen.findByRole('navigation');
}
async function expire() {
  server.use(http.post('/api/v1/auth/refresh', () => new HttpResponse(null, { status: 401 })),
    http.get('/api/v1/x', () => HttpResponse.json(problem, { status: 401 })));
  await api('/x').catch(() => {});
  await screen.findByLabelText(en.auth.email);
}

it.each([['a@test.example', 'kept', '/projects'], ['b@test.example', null, '/']])(
  'after session expiry, signing in as %s', async (next, draft, landing) => {
    const { router, user } = open('/login');
    await signIn(user, 'a@test.example');
    await router.navigate('/projects');
    await screen.findByRole('heading', { name: en.projects.search });
    sessionStorage.setItem('project-draft', 'kept');
    await expire();
    expect(sessionStorage.getItem('project-draft')).toBe('kept');
    await signIn(user, next);
    expect(sessionStorage.getItem('project-draft')).toBe(draft);
    expect(router.state.location.pathname).toBe(landing);
  });

it('clears the draft and forgets the page on explicit sign-out', async () => {
  const { router, user } = open('/login');
  await signIn(user, 'a@test.example');
  await router.navigate('/projects');
  await screen.findByRole('heading', { name: en.projects.search });
  sessionStorage.setItem('project-draft', 'x');
  await user.click(screen.getByRole('button', { name: en.nav.signOut }));
  await screen.findByLabelText(en.auth.email);
  expect(sessionStorage.getItem('project-draft')).toBeNull();
  await signIn(user, 'b@test.example');
  expect(router.state.location.pathname).toBe('/');
});

it('restores a mock session on reload', async () => {
  await signedIn();
  open('/projects');
  expect(await screen.findByRole('navigation')).toBeTruthy();
});

it('offers retry, not sign-in, when the session check fails', async () => {
  server.use(http.post('/api/v1/auth/refresh', () => new HttpResponse(null, { status: 500 })));
  const { router, user } = open('/projects');
  const retry = await screen.findByRole('button', { name: en.retry });
  expect(router.state.location.pathname).toBe('/projects');
  server.resetHandlers();
  await signedIn();
  await user.click(retry);
  expect(await screen.findByRole('navigation')).toBeTruthy();
});

it.each([[403, en.noAccess], [404, en.notFound], [500, en.error]])('shows the %i project state', async (status, text) => {
  await signedIn();
  server.use(http.get('/api/v1/projects/:id', () => HttpResponse.json(problem, { status })));
  open('/projects/p');
  expect(await screen.findByText(text)).toBeTruthy();
});

it('returns focus to the dialog opener', async () => {
  await signedIn();
  const { user } = open('/projects/demo');
  const opener = await screen.findByRole('button', { name: en.projects.invite });
  await user.click(opener);
  await user.click(screen.getByRole('button', { name: en.projects.cancel }));
  await waitFor(() => expect(document.activeElement).toBe(opener));
});

it('focuses the first invalid field and marks it', async () => {
  await signedIn();
  const { user } = open('/projects/new');
  await user.click(await screen.findByRole('button', { name: en.projects.next }));
  const title = screen.getByLabelText(en.projects.title);
  await waitFor(() => expect(document.activeElement).toBe(title));
  expect(screen.getByLabelText(en.projects.abstract).getAttribute('aria-invalid')).toBe('true');
});

it('shows only the queued message after a 429', async () => {
  await signedIn();
  server.use(http.get('/api/v1/projects/:id/similarity', () => HttpResponse.json(problem, { status: 404 })),
    http.post('/api/v1/projects/:id/similarity', () => HttpResponse.json(problem, { status: 429 })));
  const { user } = open('/projects/demo/similarity');
  await user.click(await screen.findByRole('button', { name: en.similarity.start }));
  expect(await screen.findByText(en.similarity.busy)).toBeTruthy();
  expect(screen.queryByText(en.similarity.never)).toBeNull();
});

it('selects the first match by default', async () => {
  await signedIn();
  open('/projects/demo/similarity');
  const button = await screen.findByRole('button', { name: /See matching sentences/ });
  expect(button.getAttribute('aria-pressed')).toBe('true');
});
