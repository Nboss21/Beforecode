import type { ReactNode } from 'react';
import { Navigate, useLocation, type Location } from 'react-router-dom';
import { ErrorState } from '../components/ui/ErrorState';
import { PageSkeleton } from '../components/ui/PageSkeleton';
import { useAuth } from '../features/auth/AuthContext';
import en from '../i18n/en.json';

export function RequireAuth({ role, children }: { role?: string; children: ReactNode }) {
  const { user, loading, unavailable, retry, resume } = useAuth();
  const location = useLocation();
  if (loading) return <PageSkeleton />;
  if (!user && unavailable) return <ErrorState onRetry={retry} />;
  // `resume` is false right after an explicit sign-out, so no page is remembered.
  if (!user) return <Navigate to="/login" state={resume ? { from: location } : null} replace />;
  if (role && !user.roles.includes(role)) return <p role="alert" className="p-4">{en.noAccess}</p>;
  return <>{children}</>;
}

export function GuestOnly({ children }: { children: ReactNode }) {
  const { user, loading, resume } = useAuth();
  const state: { from?: Location } | null = useLocation().state;
  if (loading) return <PageSkeleton />;
  if (user) return <Navigate to={(resume && state?.from) || '/'} replace />;
  return <>{children}</>;
}
