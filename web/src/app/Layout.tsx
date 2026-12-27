import { Suspense } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { PageSkeleton } from '../components/ui/PageSkeleton';
import { useAuth } from '../features/auth/AuthContext';
import en from '../i18n/en.json';

const link = 'flex min-h-11 min-w-11 items-center px-3 aria-[current=page]:font-bold aria-[current=page]:text-primary';

export function Layout() {
  const { user, logout } = useAuth();
  return (
    <div className="pb-24 md:pb-0">
      <nav aria-label={en.nav.label} className="fixed inset-x-0 bottom-0 z-10 flex justify-around border-t border-border bg-surface md:static md:justify-start md:border-t-0 md:border-b">
        <NavLink to="/" end className={link}>{en.nav.dashboard}</NavLink>
        <NavLink to="/projects" className={link}>{en.nav.projects}</NavLink>
        {user?.roles.includes('supervisor') && <NavLink to="/approvals" className={link}>{en.nav.approvals}</NavLink>}
        <button type="button" onClick={logout} className={`${link} md:ml-auto`}>{en.nav.signOut}</button>
      </nav>
      <main className="mx-auto max-w-[1100px] p-4">
        <Suspense fallback={<PageSkeleton />}><Outlet /></Suspense>
      </main>
    </div>
  );
}
