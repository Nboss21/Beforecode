import en from '../../i18n/en.json';

interface Props { message?: string; correlationId?: string; onRetry?: () => void }

export function ErrorState({ message = en.error, correlationId, onRetry }: Props) {
  return (
    <div role="alert" className="m-4 rounded-lg bg-danger-bg p-4 text-danger">
      <p>{message}</p>
      {correlationId && <p className="text-sm">{en.reference}: {correlationId}</p>}
      {onRetry && <button type="button" onClick={onRetry} className="mt-2 min-h-11 underline">{en.retry}</button>}
    </div>
  );
}
