import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../../api/client';
import { ApiError } from '../../api/errors';
import { keys } from '../../api/keys';
import { Banner, buttonClass, linkClass } from '../../components/shared/form';
import { ErrorState } from '../../components/ui/ErrorState';
import { PageSkeleton } from '../../components/ui/PageSkeleton';
import en from '../../i18n/en.json';
import { MatchCard, Pairs } from './MatchCard';
import type { Assessment } from './types';
import { isPending, useAssessment } from './useAssessment';

const t = en.similarity;

function Running({ status, onCheck }: { status: 'queued' | 'running'; onCheck: () => void }) {
  const [round, setRound] = useState(0);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 60_000);
    return () => clearTimeout(timer);
  }, [round]);
  return (
    <div role="status" className="flex flex-col gap-2">
      <h2 className="text-xl font-bold">{t[status]}</h2>
      <progress aria-label={t[status]} className="w-full" />
      <p>{t.usually}</p>
      {slow && (
        <>
          <p>{t.slow}</p>
          <button type="button" className={buttonClass} onClick={() => { setSlow(false); setRound(round + 1); onCheck(); }}>{t.checkAgain}</button>
        </>
      )}
    </div>
  );
}

function Report({ id, data, owner }: { id: string; data: Assessment; owner: boolean }) {
  const [selected, setSelected] = useState<string | null>(null);
  const panel = useRef<HTMLElement>(null);
  useEffect(() => { if (selected) panel.current?.focus(); }, [selected]);
  const matches = data.matches ?? [];
  const hidden = data.hidden;
  const high = matches.some((m) => m.high_overlap) || Boolean(hidden?.count && hidden.band === 'high');
  const match = matches.find((m) => m.id === selected) ?? matches[0];
  return (
    <>
      {!high && (
        <>
          <Banner tone="success">{t.noHigh}</Banner>
          {matches.length > 0 && <p>{t.closest}</p>}
          <Link to={`/projects/${id}/lifecycle`} className={linkClass}>{t.lifecycle}</Link>
        </>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <section>
          <h2 className="text-xl font-bold">{t.matches}</h2>
          {matches.length === 0 && !hidden?.count && <p>{t.noMatches}</p>}
          <ul className="flex flex-col gap-3">
            {matches.map((m) => <MatchCard key={m.id} projectId={id} match={m} owner={owner} selected={m.id === match?.id} onSelect={() => setSelected(m.id)} />)}
            {/* Only count and band are ever rendered for hidden projects. */}
            {Boolean(hidden?.count) && hidden && (
              <li className="rounded-lg border border-border bg-surface p-4">
                {hidden.count === 1 ? t.hiddenOne : `${hidden.count} ${t.hiddenMany}`} {t.bands[hidden.band]}
                <span className="block text-sm text-muted">{t.private}</span>
              </li>
            )}
          </ul>
        </section>
        {match && (
          <section ref={panel} tabIndex={-1} aria-label={`${t.see}: ${match.project.title}`} className="hidden flex-col gap-3 self-start break-words lg:flex">
            <h2 className="text-xl font-bold">{match.project.title}</h2>
            <Pairs match={match} />
          </section>
        )}
      </div>
    </>
  );
}

export default function SimilarityPage() {
  const { id = '' } = useParams();
  const queries = useQueryClient();
  const project = useQuery({ queryKey: keys.project(id), queryFn: () => api<{ allowed_actions: string[] }>(`/projects/${encodeURIComponent(id)}`) });
  const assessment = useAssessment(id, project.isSuccess);
  const start = useMutation({
    mutationFn: () => api<{ id: string; status: string }>(`/projects/${encodeURIComponent(id)}/similarity`, { method: 'POST' }),
    onSettled: () => queries.invalidateQueries({ queryKey: keys.similarity(id) }),
  });

  const owner = Boolean(project.data?.allowed_actions.includes('check_similarity'));
  const data = assessment.data;
  const failure = project.error ?? (data === undefined ? assessment.error : null);
  const error = failure instanceof ApiError ? failure : null;
  const startStatus = start.error instanceof ApiError ? start.error.status : 0;

  let body;
  if (error?.status === 404) body = <p>{en.notFound}</p>;
  else if (error?.status === 403) body = <p role="alert">{t.forbidden}</p>;
  else if (failure) body = <ErrorState correlationId={error?.body.correlation_id} onRetry={() => void (project.isError ? project.refetch() : assessment.refetch())} />;
  else if (data === undefined) body = <PageSkeleton />;
  else {
    body = (
      <>
        {start.isError && <Banner tone="error">{startStatus === 429 ? t.busy : startStatus === 403 ? t.forbidden : en.error}</Banner>}
        {assessment.isError && <ErrorState onRetry={() => void assessment.refetch()} />}
        {data === null && !start.isError && <p>{t.never}</p>}
        {data?.status === 'failed' && <Banner tone="error">{t.failed}</Banner>}
        {data && isPending(data.status) && <Running status={data.status === 'queued' ? 'queued' : 'running'} onCheck={() => void assessment.refetch()} />}
        {data?.status === 'done' && <Report id={id} data={data} owner={owner} />}
        {owner && !isPending(data?.status) && (
          <button type="button" className={buttonClass} disabled={start.isPending} onClick={() => start.mutate()}>{data ? t.rerun : t.start}</button>
        )}
      </>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">{t.title}</h1>
      <p role="note" className="rounded-lg border border-warning bg-warning-bg p-3 font-bold text-warning">{t.advisory}</p>
      {body}
    </div>
  );
}
