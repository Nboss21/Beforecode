import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../../../api/client';
import { ApiError } from '../../../api/errors';
import { keys } from '../../../api/keys';
import { Banner, Field, secondaryClass } from '../../../components/shared/form';
import { ErrorState } from '../../../components/ui/ErrorState';
import { PageSkeleton } from '../../../components/ui/PageSkeleton';
import en from '../../../i18n/en.json';
import { categories, states, type ProjectPage } from '../types';

const t = en.projects;
const names = ['q', 'state', 'category', 'technology', 'year', 'department', 'sort', 'page'];
const button = 'min-h-11 rounded-lg border border-border px-3 disabled:opacity-50';

function Debounced({ name, value, type, commit }: { name: 'q' | 'technology' | 'year' | 'department'; value: string; type?: string; commit: (v: string) => void }) {
  const [text, setText] = useState(value);
  const [previous, setPrevious] = useState(value);
  if (value !== previous) { setPrevious(value); setText(value); }
  useEffect(() => {
    if (text === value) return;
    const timer = setTimeout(() => commit(text), 300);
    return () => clearTimeout(timer);
  }, [text, value, commit]);
  return <Field label={t[name]} type={type ?? 'search'} value={text} onChange={(e) => setText(e.target.value)} />;
}

export default function SearchPage() {
  const [params, setParams] = useSearchParams();
  const [ignored, setIgnored] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const filters = Object.fromEntries([...params].filter(([k, v]) => names.includes(k) && v));
  const query = useQuery({
    queryKey: keys.projects(filters),
    queryFn: () => api<ProjectPage>(`/projects?${new URLSearchParams(filters)}`),
  });

  const set = (name: string, value: string, replace = false) => setParams((old) => {
    const next = new URLSearchParams(old);
    if (value) next.set(name, value); else next.delete(name);
    if (name !== 'page') next.delete('page');
    return next;
  }, { replace });

  const bad = query.error instanceof ApiError && query.error.status === 400
    ? Object.keys(query.error.body.fields ?? {}).filter((k) => k in filters) : [];
  const badKeys = bad.join();
  useEffect(() => {
    if (!badKeys) return;
    setIgnored(true);
    setParams((old) => {
      const next = new URLSearchParams(old);
      badKeys.split(',').forEach((k) => next.delete(k));
      return next;
    }, { replace: true });
  }, [badKeys, setParams]);

  const select = (name: 'state' | 'category' | 'sort', options: [string, string][]) => (
    <label className="flex flex-col gap-1">{name === 'sort' ? t.sort : t[name]}
      <select value={params.get(name) ?? ''} onChange={(e) => set(name, e.target.value)} className="min-h-11 rounded-lg border border-border bg-surface px-3">
        {options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
    </label>
  );
  const data = query.data;
  const page = Number(params.get('page')) || 1;
  const clear = <button type="button" className={button} onClick={() => { setIgnored(false); setParams({}); }}>{t.clear}</button>;

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">{t.search}</h1>
      <Link to="/projects/new" className={secondaryClass}>{t.new}</Link>
      <div className="grid gap-4 md:grid-cols-[260px_1fr]">
        <form role="search" onSubmit={(e) => e.preventDefault()} className="flex flex-col gap-3">
          <Debounced name="q" value={params.get('q') ?? ''} commit={(v) => set('q', v, true)} />
          <button type="button" className={`${button} md:hidden`} aria-expanded={showFilters} aria-controls="filters" onClick={() => setShowFilters(!showFilters)}>
            {t.filters} ({Object.keys(filters).filter((k) => !['q', 'sort', 'page'].includes(k)).length})
          </button>
          <div id="filters" className={`flex-col gap-3 md:flex ${showFilters ? 'flex' : 'hidden'}`}>
          {(['technology', 'year', 'department'] as const).map((name) => (
            <Debounced key={name} name={name} type={name === 'year' ? 'number' : undefined} value={params.get(name) ?? ''} commit={(v) => set(name, v, true)} />
          ))}
          {select('state', [['', t.any], ...states.map((s): [string, string] => [s, t.states[s]])])}
          {select('category', [['', t.any], ...categories.map((c): [string, string] => [c, t.categories[c]])])}
          {select('sort', [['', t.newest], ['title', t.titleSort]])}
          {clear}
          </div>
        </form>
        <section aria-live="polite" className="flex flex-col gap-3">
          {ignored && <Banner tone="error">{t.badFilter}</Banner>}
          {query.isPending && <PageSkeleton />}
          {query.isError && !badKeys && (
            <ErrorState correlationId={query.error instanceof ApiError ? query.error.body.correlation_id : undefined} onRetry={() => void query.refetch()} />
          )}
          {data && data.items.length === 0 && <><p>{t.none}</p>{clear}</>}
          {data && data.items.length > 0 && (
            <>
              <p>{data.total} {data.total === 1 ? t.oneResult : t.results}, {params.get('sort') === 'title' ? t.byTitle : t.newestFirst}</p>
              <ul className="grid gap-3 xl:grid-cols-2">
                {data.items.map((p) => (
                  <li key={p.id}>
                    <Link to={`/projects/${p.id}`} className="block h-full rounded-lg border border-border bg-surface p-4">
                      <strong className="break-words">{p.title}</strong>
                      <p className="text-sm text-muted">{[t.states[p.state], p.category && t.categories[p.category], p.academic_year].filter(Boolean).join(', ')}</p>
                      <p className="text-sm">{p.technologies?.slice(0, 3).join(', ')}</p>
                    </Link>
                  </li>
                ))}
              </ul>
              {data.total > data.page_size && (
                <nav aria-label={t.page} className="flex items-center justify-between">
                  <button type="button" className={button} disabled={page <= 1} onClick={() => set('page', String(page - 1))}>{t.previous}</button>
                  <span>{t.page} {page} / {Math.ceil(data.total / data.page_size)}</span>
                  <button type="button" className={button} disabled={page * data.page_size >= data.total} onClick={() => set('page', String(page + 1))}>{t.next}</button>
                </nav>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
