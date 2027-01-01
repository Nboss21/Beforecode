import { lazy, Suspense, type ComponentType } from 'react';
import { createBrowserRouter, type RouteObject } from 'react-router-dom';
import { ErrorState } from '../components/ui/ErrorState';
import { PageSkeleton } from '../components/ui/PageSkeleton';
import { GuestOnly, RequireAuth } from './guards';
import { Layout } from './Layout';
import Placeholder from './Placeholder';

// Every unbuilt screen uses the placeholder. Replace `element` with a lazy page as each one lands.
const lazyPage = (path: string, Page: ComponentType): RouteObject => ({ path, element: <Page />, errorElement: <ErrorState onRetry={() => window.location.reload()} /> });
const page = (path: string): RouteObject => ({ path, element: <Placeholder />, errorElement: <ErrorState onRetry={() => window.location.reload()} /> });

const guest = (path: string, Page: ComponentType): RouteObject => ({
  path,
  element: <GuestOnly><Suspense fallback={<PageSkeleton />}><Page /></Suspense></GuestOnly>,
  errorElement: <ErrorState onRetry={() => window.location.reload()} />,
});

export const routes: RouteObject[] = [
  guest('/register', lazy(() => import('../features/auth/pages/RegisterPage'))),
  guest('/login', lazy(() => import('../features/auth/pages/LoginPage'))),
  guest('/verify', lazy(() => import('../features/auth/pages/VerifyPage'))),
  {
    element: <RequireAuth><Layout /></RequireAuth>,
    errorElement: <ErrorState onRetry={() => window.location.reload()} />,
    children: [
      lazyPage('/projects', lazy(() => import('../features/projects/pages/SearchPage'))),
      lazyPage('/projects/new', lazy(() => import('../features/projects/pages/ProjectFormPage'))),
      lazyPage('/projects/:id', lazy(() => import('../features/projects/pages/ProjectDetailPage'))),
      lazyPage('/projects/:id/similarity', lazy(() => import('../features/similarity/SimilarityPage'))),
      ...['/', '/projects/:id/lifecycle',
        '/projects/:id/documents', '/projects/:id/documents/:docId', '/projects/:id/documents/:docId/history'].map(page),
      { path: '/approvals', element: <RequireAuth role="supervisor"><Placeholder /></RequireAuth>, errorElement: <ErrorState onRetry={() => window.location.reload()} /> },
    ],
  },
  { path: '*', element: <Placeholder notFound /> },
];

export const router = createBrowserRouter(routes);
