import { useEffect, useId, useRef, useState, type ReactNode } from 'react';

/** Native modal dialog: traps focus and closes on Escape. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [opener] = useState(() => document.activeElement);
  useEffect(() => {
    const el = ref.current;
    if (el && !el.open) {
      if (typeof el.showModal === 'function') el.showModal();
      else el.setAttribute('open', '');
    }
    return () => { if (opener instanceof HTMLElement) opener.focus(); };
  }, [opener]);
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }}
      className="m-auto max-h-[90vh] w-[min(560px,95vw)] rounded-lg p-4">
      <h2 id={id} className="mb-3 text-xl font-bold">{title}</h2>
      <div className="flex flex-col gap-3">{children}</div>
    </dialog>
  );
}
