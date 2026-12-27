import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useForm, useWatch } from 'react-hook-form';
import { z } from 'zod';
import { api } from '../../api/client';
import { ApiError } from '../../api/errors';
import { keys } from '../../api/keys';
import { Banner, SubmitButton } from '../../components/shared/form';
import { errorMessage } from '../../components/shared/errorMessage';
import en from '../../i18n/en.json';
import type { Match } from './types';

const t = en.similarity;
const schema = z.object({ text: z.string().trim().min(1, t.statementError).max(2000, t.statementError) });

function StatementEditor({ projectId, match }: { projectId: string; match: Match }) {
  const queries = useQueryClient();
  const { register, handleSubmit, setError, control, formState: { errors } } = useForm({
    resolver: zodResolver(schema), defaultValues: { text: match.statement ?? '' },
  });
  const length = useWatch({ control, name: 'text' }).length;
  const save = useMutation({
    mutationFn: (body: { text: string }) => api<void>(`/similarity/matches/${encodeURIComponent(match.id)}/statement`, { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: () => queries.invalidateQueries({ queryKey: keys.similarity(projectId) }),
    onError: (error) => {
      const message = error instanceof ApiError ? error.body.fields?.text : undefined;
      if (message) setError('text', { message });
    },
  });
  const forbidden = save.error instanceof ApiError && save.error.status === 403;
  const id = `statement-${match.id}`;
  return (
    <form noValidate onSubmit={handleSubmit((v) => save.mutate(v))} className="flex flex-col gap-2">
      <label htmlFor={id}>{t.statement}{match.high_overlap && ` ${t.required}`}</label>
      <textarea id={id} rows={4} aria-invalid={Boolean(errors.text)} aria-describedby={errors.text ? `${id}-error` : undefined}
        className="w-full rounded-lg border border-border bg-surface p-2" {...register('text')} />
      <p className="text-sm text-muted">{length.toLocaleString('en')} / 2,000</p>
      {errors.text && <p id={`${id}-error`} className="text-sm text-danger">{errors.text.message}</p>}
      {save.isError && !errors.text && <Banner tone="error">{forbidden ? t.forbidden : errorMessage(save.error)}</Banner>}
      {save.isSuccess && <Banner tone="success">{t.saved}</Banner>}
      <SubmitButton sending={save.isPending}>{t.save}</SubmitButton>
    </form>
  );
}

export function Pairs({ match }: { match: Match }) {
  if (!match.pairs?.length) return <p>{t.noPairs}</p>;
  return match.pairs.slice(0, 3).map((pair, i) => (
    <dl key={i} className="grid gap-2 rounded-lg border border-border bg-surface p-3 sm:grid-cols-2">
      <div><dt className="font-bold">{t.yours}</dt><dd>{pair.yours}</dd></div>
      <div><dt className="font-bold">{t.theirs}</dt><dd>{pair.theirs}</dd></div>
    </dl>
  ));
}

interface Props { projectId: string; match: Match; owner: boolean; selected: boolean; onSelect: () => void }

export function MatchCard({ projectId, match, owner, selected, onSelect }: Props) {
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-border bg-surface p-4 break-words">
      <h3 className="font-bold">{match.project.title}</h3>
      {!match.high_overlap && <p className="text-sm text-muted">{t.below}</p>}
      {match.high_overlap && <p className="self-start rounded-lg bg-warning-bg px-2 text-warning">⚠ {t.high}</p>}
      <label className="text-sm">{t.score}: {match.score.toFixed(2)}
        <progress value={match.score} max={1} className="block w-full" />
      </label>
      <p className="text-sm text-muted">
        {(['title', 'problem', 'objectives'] as const).flatMap((name) => {
          const score = match.fields?.[name];
          return score === undefined ? [] : [`${t.fields[name]} ${score.toFixed(2)}`];
        }).join(', ')}
      </p>
      <button type="button" aria-pressed={selected} onClick={onSelect} className="min-h-11 rounded-lg border border-border">
        {t.see}<span className="sr-only">: {match.project.title}</span>
      </button>
      {selected && <div className="flex flex-col gap-2 lg:hidden"><Pairs match={match} /></div>}
      {owner ? (match.high_overlap || match.statement) && <StatementEditor projectId={projectId} match={match} />
        : match.statement && <p className="whitespace-pre-wrap">{match.statement}</p>}
    </li>
  );
}
