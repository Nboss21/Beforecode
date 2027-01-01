import { cleanup } from '@testing-library/react';
import { afterAll, afterEach, beforeAll, beforeEach } from 'vitest';
import { addUser } from '../mocks/db';
import { server } from './server';

beforeAll(async () => {
  server.listen({ onUnhandledRequest: 'error' });
  // Preload lazy route modules so cold Vite transforms don't race Suspense/findBy timeouts.
  await Promise.all([
    import('../features/auth/pages/RegisterPage'),
    import('../features/auth/pages/LoginPage'),
    import('../features/auth/pages/VerifyPage'),
    import('../features/projects/pages/SearchPage'),
    import('../features/projects/pages/ProjectFormPage'),
    import('../features/projects/pages/ProjectDetailPage'),
    import('../features/similarity/SimilarityPage'),
  ]);
});
beforeEach(async () => {
  await addUser('a@test.example', 'river-stone-42x', true);
  await addUser('b@test.example', 'river-stone-42x', true);
});
afterEach(() => { cleanup(); server.resetHandlers(); sessionStorage.clear(); localStorage.clear(); });
afterAll(() => server.close());
