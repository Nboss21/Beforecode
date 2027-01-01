import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { routes } from '../app/router';
import { AuthProvider } from '../features/auth/AuthContext';
import { SEED_EMAIL, startSession } from '../mocks/db';
import en from '../i18n/en.json';
import { sampleAssessment } from '../mocks/handlers/similarity';
import { server } from './server';

const t = en.similarity;
const url = '/api/v1/projects/:id/similarity';
beforeEach(async () => { await startSession(SEED_EMAIL); });
afterEach(() => { vi.useRealTimers(); });

function open() {
  const router = createMemoryRouter(routes, { initialEntries: ['/projects/demo/similarity'] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><RouterProvider router={router} /></AuthProvider></QueryClientProvider>);
  return userEvent.setup();
}
const answer = (body: object, status = 200) => http.get(url, () => HttpResponse.json(body, { status }));
const problem = { code: 'MOCK', message: 'm', correlation_id: 'c' };

it('shows results, sentence pairs, and only count and band for hidden projects', async () => {
  server.use(answer({ ...sampleAssessment, hidden: { count: 1, band: 'high', title: 'SECRET' } }));
  const user = open();
  expect(await screen.findByText(`${t.hiddenOne} High`)).toBeTruthy();
  expect(screen.getByText(t.advisory)).toBeTruthy();
  expect(document.body.textContent).not.toContain('SECRET');
  await user.click(screen.getByRole('button', { name: /See matching sentences/ }));
  expect(screen.getAllByText('Locate empty library seats.').length).toBeGreaterThan(0);
});

it('never uses verdict wording', () => {
  expect(JSON.stringify(en)).not.toMatch(/plagiari|copied|unoriginal/i);
});

it('offers to start when never run', async () => {
  server.use(answer(problem, 404));
  open();
  expect(await screen.findByText(t.never)).toBeTruthy();
  expect(screen.getByRole('button', { name: t.start })).toBeTruthy();
});

it('explains a failed check', async () => {
  server.use(answer({ status: 'failed' }));
  open();
  expect(await screen.findByText(t.failed)).toBeTruthy();
});

it('says a 429 check is queued', async () => {
  server.use(answer(problem, 404), http.post(url, () => HttpResponse.json(problem, { status: 429 })));
  const user = open();
  await user.click(await screen.findByRole('button', { name: t.start }));
  expect(await screen.findByText(t.busy)).toBeTruthy();
});

it('validates and saves a statement', async () => {
  let sent: unknown;
  server.use(http.put('/api/v1/similarity/matches/:id/statement', async ({ request }) => { sent = await request.json(); return new HttpResponse(null, { status: 200 }); }));
  const user = open();
  await user.click(await screen.findByRole('button', { name: t.save }));
  expect(await screen.findByText(t.statementError)).toBeTruthy();
  await user.type(screen.getByLabelText(t.statement, { exact: false }), 'Ours uses sensors.');
  await user.click(screen.getByRole('button', { name: t.save }));
  expect(await screen.findByText(t.saved)).toBeTruthy();
  expect(sent).toEqual({ text: 'Ours uses sensors.' });
});

it('polls every 2 seconds, warns after 60, and stops when done', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let calls = 0;
  let status = 'running';
  server.use(http.get(url, () => { calls++; return HttpResponse.json({ status }); }));
  open();
  expect(await screen.findByRole('heading', { name: t.running })).toBeTruthy();
  await act(() => vi.advanceTimersByTimeAsync(61_000));
  expect(calls).toBeGreaterThan(5);
  expect(screen.getByText(t.slow)).toBeTruthy();
  status = 'done';
  await act(() => vi.advanceTimersByTimeAsync(4_000));
  expect(await screen.findByText(t.noHigh)).toBeTruthy();
  const settled = calls;
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(calls).toBe(settled);
});
