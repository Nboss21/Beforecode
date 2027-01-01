import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, expect, it } from 'vitest';
import { routes } from '../app/router';
import { AuthProvider } from '../features/auth/AuthContext';
import { SEED_EMAIL, startSession } from '../mocks/db';
import en from '../i18n/en.json';
import { server } from './server';

const t = en.projects;
beforeEach(async () => { await startSession(SEED_EMAIL); });

function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><RouterProvider router={router} /></AuthProvider></QueryClientProvider>);
  return { router, user: userEvent.setup() };
}

it('debounces search into the URL and restores it', async () => {
  const seen: string[] = [];
  server.use(http.get('/api/v1/projects', ({ request }) => {
    seen.push(new URL(request.url).search);
    return HttpResponse.json({ items: [], page: 1, page_size: 20, total: 0 });
  }));
  const { router, user } = open('/projects?state=ongoing');
  await user.type(await screen.findByLabelText(t.q), 'seat');
  await waitFor(() => expect(router.state.location.search).toBe('?state=ongoing&q=seat'));
  await waitFor(() => expect(seen).toEqual(['?state=ongoing', '?state=ongoing&q=seat']));
  expect(await screen.findByText(t.none)).toBeTruthy();
});

const draft = { title: 'Library seats', abstract: 'a', category: 'research', keywords: ['seat'], problem_statement: 'p', objectives: 'o', technologies: ['React'], academic_year: 2026, visibility: 'private' };

it('validates each step', async () => {
  const { user } = open('/projects/new');
  await user.click(await screen.findByRole('button', { name: t.next }));
  expect(await screen.findByText(t.titleError)).toBeTruthy();
});

it('keeps the draft, submits once and clears it', async () => {
  let posts = 0;
  server.use(http.post('/api/v1/projects', () => { posts++; return HttpResponse.json({ id: 'x', allowed_actions: [] }, { status: 201 }); }));
  sessionStorage.setItem('project-draft', JSON.stringify(draft));
  const { user } = open('/projects/new');
  expect(await screen.findByDisplayValue('Library seats')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: t.next }));
  await user.click(await screen.findByRole('button', { name: t.next }));
  expect(posts).toBe(0);
  await user.dblClick(await screen.findByRole('button', { name: t.submit }));
  expect(await screen.findByText(t.created)).toBeTruthy();
  expect(posts).toBe(1);
  expect(sessionStorage.getItem('project-draft')).toBeNull();
});

it('jumps to the first step with a server error', async () => {
  server.use(http.post('/api/v1/projects', () => HttpResponse.json({ code: 'MOCK', message: 'm', correlation_id: 'c', fields: { title: 'Taken title' } }, { status: 400 })));
  sessionStorage.setItem('project-draft', JSON.stringify(draft));
  const { user } = open('/projects/new');
  await user.click(await screen.findByRole('button', { name: t.next }));
  await user.click(await screen.findByRole('button', { name: t.next }));
  await user.click(await screen.findByRole('button', { name: t.submit }));
  expect(await screen.findByText('Taken title')).toBeTruthy();
});

it('shows only permitted actions and no team links to visitors', async () => {
  server.use(http.get('/api/v1/projects/:id', () => HttpResponse.json({ id: 'v', title: 'Visible', state: 'proposed', allowed_actions: [] })));
  open('/projects/v');
  expect(await screen.findByRole('heading', { name: 'Visible' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: t.edit })).toBeNull();
  expect(screen.queryByRole('link', { name: t.documents })).toBeNull();
});

it('shows not found for a 404', async () => {
  server.use(http.get('/api/v1/projects/:id', () => HttpResponse.json({ code: 'NOT_FOUND', message: 'm', correlation_id: 'c' }, { status: 404 })));
  open('/projects/nope');
  expect(await screen.findByText(en.notFound)).toBeTruthy();
});
