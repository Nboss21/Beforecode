import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { StrictMode } from 'react';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { expect, it } from 'vitest';
import { routes } from '../app/router';
import { AuthProvider } from '../features/auth/AuthContext';
import en from '../i18n/en.json';
import { server } from './server';

const t = en.auth;
function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<StrictMode><QueryClientProvider client={new QueryClient()}><AuthProvider><RouterProvider router={router} /></AuthProvider></QueryClientProvider></StrictMode>);
  return { router, user: userEvent.setup() };
}

it('validates sign up, then submits with Enter and shows the neutral message', async () => {
  const { user } = open('/register');
  expect(await screen.findByText(t.passwordRule)).toBeTruthy();
  await user.type(screen.getByLabelText(t.password), 'short{Enter}');
  expect(await screen.findByText(t.passwordError)).toBeTruthy();
  await user.type(screen.getByLabelText(t.fullName), 'Test Student');
  await user.type(screen.getByLabelText(t.astuEmail), 'a@test.example');
  await user.type(screen.getByLabelText(t.password), '-and-longer{Enter}');
  expect(await screen.findByRole('heading', { name: t.checkInbox })).toBeTruthy();
});

async function signIn(path: string, password: string) {
  const view = open(path);
  await view.user.type(await screen.findByLabelText(t.email), 'a@test.example');
  await view.user.type(screen.getByLabelText(t.password), `${password}{Enter}`);
  return view;
}

it('shows one general message for bad credentials', async () => {
  await signIn('/login', 'wrong-password');
  expect((await screen.findByRole('alert')).textContent).toBe(t.badCredentials);
});

it('keeps entries and explains when offline', async () => {
  server.use(http.post('/api/v1/auth/login', () => HttpResponse.error()));
  await signIn('/login', 'river-stone-42x');
  expect((await screen.findByRole('alert')).textContent).toBe(t.offline);
  expect(screen.getByLabelText<HTMLInputElement>(t.email).value).toBe('a@test.example');
});

it('returns to the requested page without storing the token', async () => {
  const { router } = await signIn('/projects?q=library', 'river-stone-42x');
  await screen.findByRole('navigation');
  expect(router.state.location.pathname + router.state.location.search).toBe('/projects?q=library');
  expect(JSON.stringify(localStorage)).not.toMatch(/river-stone/);
  expect(JSON.stringify(sessionStorage)).not.toMatch(/mock-token|a@test|river-stone/);
});

it('verifies a token once', async () => {
  let calls = 0;
  server.use(http.post('/api/v1/auth/verify-email', () => { calls++; return new HttpResponse(null, { status: 200 }); }));
  open('/verify?token=abc');
  expect(await screen.findByText(t.verified)).toBeTruthy();
  expect(calls).toBe(1);
});

it('offers a new link when the token is expired', async () => {
  open('/verify?token=expired');
  expect(await screen.findByText(t.badLink)).toBeTruthy();
  expect(screen.getByRole('button', { name: t.sendLink })).toBeTruthy();
});
