import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { expect, it } from 'vitest';
import { routes } from '../app/router';
import { AuthProvider } from '../features/auth/AuthContext';
import en from '../i18n/en.json';
import { load } from '../mocks/db';

const t = en.auth;
/** A fresh app over the same storage behaves like a page load. */
function open(path: string) {
  cleanup();
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><RouterProvider router={router} /></AuthProvider></QueryClientProvider>);
  return userEvent.setup();
}
async function signIn(email: string, password: string) {
  const user = open('/login');
  await user.type(await screen.findByLabelText(t.email), email);
  await user.type(screen.getByLabelText(t.password), `${password}{Enter}`);
  return user;
}
const rejected = async () => {
  expect((await screen.findByRole('alert')).textContent).toBe(t.badCredentials);
  expect(screen.queryByRole('navigation')).toBeNull();
};

it.each([['nobody@test.example', 'river-stone-42x'], ['a@test.example', 'not-the-password']])('rejects %s with %s', async (email, password) => {
  await signIn(email, password);
  await rejected();
});

it('register, verify, sign in, reload, sign out', async () => {
  let user = open('/register');
  await user.type(await screen.findByLabelText(t.astuEmail), 'peter@example.com');
  await user.type(screen.getByLabelText(t.fullName), 'Peter Test');
  await user.type(screen.getByLabelText(t.password), 'Blue-Harbor-77{Enter}');
  await screen.findByRole('heading', { name: t.checkInbox });

  await signIn('peter@example.com', 'Blue-Harbor-77');
  await rejected();

  open('/verify?token=mock-verify:peter@example.com');
  await screen.findByText(t.verified);
  user = await signIn('peter@example.com', 'Blue-Harbor-77');
  await screen.findByRole('navigation');

  user = open('/projects');
  await user.click(await screen.findByRole('button', { name: en.nav.signOut }));
  await screen.findByLabelText(t.email);
  expect((await load()).session).toBeNull();

  open('/projects');
  expect(await screen.findByRole('heading', { name: t.signIn })).toBeTruthy();
});

it('does not replace a password when an email registers twice', async () => {
  const user = open('/register');
  await user.type(await screen.findByLabelText(t.astuEmail), 'a@test.example');
  await user.type(screen.getByLabelText(t.fullName), 'Someone Else');
  await user.type(screen.getByLabelText(t.password), 'Another-Secret-9{Enter}');
  await screen.findByRole('heading', { name: t.checkInbox });
  await signIn('a@test.example', 'Another-Secret-9');
  await rejected();
});
