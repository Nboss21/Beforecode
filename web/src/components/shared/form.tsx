import { useId, useState, type ComponentPropsWithRef, type ReactNode } from 'react';
import en from '../../i18n/en.json';

export const secondaryClass = 'flex min-h-11 min-w-11 items-center justify-center rounded-lg border border-primary bg-surface px-4 text-primary';
export const linkClass = 'flex min-w-11 min-h-11 items-center justify-center text-primary underline';
export const buttonClass = 'relative min-h-11 w-full rounded-lg bg-primary px-4 font-bold text-white hover:bg-primary-hover disabled:cursor-wait';

export function Banner({ tone, children }: { tone: 'error' | 'success'; children: ReactNode }) {
  const color = tone === 'error' ? 'bg-danger-bg text-danger' : 'bg-success-bg text-success';
  return <div role={tone === 'error' ? 'alert' : 'status'} className={`rounded-lg p-3 ${color}`}>{children}</div>;
}

type FieldProps = ComponentPropsWithRef<'input'> & { label: string; error?: string; hint?: string };

export function Field({ label, error, hint, type, ...input }: FieldProps) {
  const id = useId();
  const [shown, setShown] = useState(false);
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ');
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id}>{label}</label>
      <div className="flex gap-2">
        <input {...input} id={id} type={type === 'password' && shown ? 'text' : type}
          aria-invalid={Boolean(error)} aria-describedby={described || undefined}
          className="min-h-11 w-full min-w-0 rounded-lg border border-border bg-surface px-3 aria-[invalid=true]:border-danger" />
        {type === 'password' && (
          <button type="button" aria-pressed={shown} aria-controls={id} onClick={() => setShown(!shown)} className="min-h-11 min-w-16 text-primary">
            {shown ? en.auth.hide : en.auth.show}
          </button>
        )}
      </div>
      {hint && <p id={`${id}-hint`} className="text-sm text-muted">{hint}</p>}
      {error && <p id={`${id}-error`} className="text-sm text-danger">{error}</p>}
    </div>
  );
}

export function SubmitButton({ sending, children }: { sending: boolean; children: ReactNode }) {
  return (
    <button type="submit" disabled={sending} aria-busy={sending} className={buttonClass}>
      <span className={sending ? 'opacity-0' : ''}>{children}</span>
      {sending && <span aria-hidden="true" className="absolute inset-0 m-auto size-5 animate-spin rounded-full border-2 border-white border-t-transparent" />}
    </button>
  );
}
