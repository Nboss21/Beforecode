import en from '../../i18n/en.json';

export function PageSkeleton() {
  return <div role="status" aria-label={en.loading} className="m-4 h-40 animate-pulse rounded-lg bg-gray-200" />;
}
