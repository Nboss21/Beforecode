import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, expect, it } from 'vitest';
import { routes } from '../app/router';
import { AuthProvider } from '../features/auth/AuthContext';
import en from '../i18n/en.json';
import { load, save, SEED_EMAIL, startSession } from '../mocks/db';

beforeEach(async () => {
  const db = await load();
  db.projects = [{ id: 'p', title: 'P', state: 'proposed', visibility: 'private', owner: SEED_EMAIL, contributors: ['a@test.example'], supervisor: 'b@test.example' }];
  db.reports = { p: { readyAt: 0, statements: {} } };
  save(db);
});

it.each([['contributor', 'a@test.example', 1], ['supervisor', 'b@test.example', 0]])('shows the %s the report link only if the server allows it', async (_role, email, links) => {
  await startSession(email);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><AuthProvider><RouterProvider router={createMemoryRouter(routes, { initialEntries: ['/projects/p'] })} /></AuthProvider></QueryClientProvider>);
  await screen.findByRole('heading', { name: 'P' });
  // Wait until every request has settled before counting.
  await new Promise((resolve) => setTimeout(resolve, 300));
  expect(screen.queryAllByRole('link', { name: en.projects.viewReport })).toHaveLength(links);
  expect(screen.queryByRole('link', { name: en.projects.check })).toBeNull();
});
