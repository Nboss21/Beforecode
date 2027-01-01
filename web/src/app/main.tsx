import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from 'react-router-dom';
import '../index.css';
import { Providers } from './providers';
import { router } from './router';

async function start() {
  if (import.meta.env.DEV && import.meta.env.VITE_MOCK === 'true') {
    const { worker } = await import('../mocks/browser');
    // quiet: MSW's request log would print passwords and tokens.
    await worker.start({ onUnhandledRequest: 'bypass', quiet: true });
  }
  const root = document.getElementById('root');
  if (root) createRoot(root).render(<StrictMode><Providers><RouterProvider router={router} /></Providers></StrictMode>);
}

void start();
