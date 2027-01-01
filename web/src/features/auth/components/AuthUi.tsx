import type { ReactNode } from 'react';
import en from '../../../i18n/en.json';

export { Banner, buttonClass, Field, linkClass, secondaryClass, SubmitButton } from '../../../components/shared/form';

export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex max-w-[560px] flex-col gap-4 p-4">
      <p className="font-bold">{en.appName}</p>
      <h1 className="text-2xl font-bold">{title}</h1>
      {children}
    </main>
  );
}
