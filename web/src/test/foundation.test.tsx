import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { expect, it } from 'vitest';
import { api, setToken } from '../api/client';
import { RequireAuth } from '../app/guards';
import { AuthProvider, useAuth } from '../features/auth/AuthContext';
import { startSession } from '../mocks/db';
import { server } from './server';

const denied = () => HttpResponse.json({ code: 'X', message: 'no', correlation_id: 'c' }, { status: 401 });

it('shares one refresh and retries each request once', async () => {
  let refreshes = 0;
  let calls = 0;
  server.use(
    http.post('/api/v1/auth/refresh', () => { refreshes++; return HttpResponse.json({ access_token: 't' }); }),
    http.get('/api/v1/thing', () => { calls++; return denied(); }),
  );
  setToken('old');
  const results = await Promise.allSettled([api('/thing'), api('/thing')]);
  expect(results.map((r) => r.status)).toEqual(['rejected', 'rejected']);
  expect(refreshes).toBe(1);
  expect(calls).toBe(4);
});

it('keeps the HTTP status and handles 204', async () => {
  server.use(http.get('/api/v1/thing', () => HttpResponse.json({ code: 'LOCKED', message: 'm', correlation_id: 'c' }, { status: 423 })));
  await expect(api('/thing')).rejects.toMatchObject({ status: 423, body: { code: 'LOCKED' } });
  await expect(api('/auth/logout', { method: 'POST' })).resolves.toBeUndefined();
});

function SignOut() {
  const { logout } = useAuth();
  return <button onClick={logout}>out</button>;
}

const app = (client: QueryClient) => render(
  <QueryClientProvider client={client}><AuthProvider><MemoryRouter initialEntries={['/private']}><Routes>
    <Route path="/private" element={<RequireAuth><SignOut /></RequireAuth>} />
    <Route path="/login" element={<p>login page</p>} />
  </Routes></MemoryRouter></AuthProvider></QueryClientProvider>,
);

it('redirects a signed-out visitor', async () => {
  app(new QueryClient());
  expect(await screen.findByText('login page')).toBeTruthy();
});

it('clears the session even when logout fails', async () => {
  await startSession('a@test.example');
  server.use(
    http.post('/api/v1/auth/logout', () => HttpResponse.error()),
  );
  const client = new QueryClient();
  app(client);
  await userEvent.click(await screen.findByText('out'));
  await screen.findByText('login page');
  await waitFor(() => expect(client.getQueryData(['me'])).toBeUndefined());
  expect(sessionStorage.length).toBe(0);
});
