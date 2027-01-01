import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { FormProvider, useForm } from 'react-hook-form';
import { Link, useParams } from 'react-router-dom';
import { z } from 'zod';
import { api } from '../../../api/client';
import { ApiError } from '../../../api/errors';
import { keys } from '../../../api/keys';
import { Banner, buttonClass, Field, linkClass, secondaryClass, SubmitButton } from '../../../components/shared/form';
import { ErrorState } from '../../../components/ui/ErrorState';
import { PageSkeleton } from '../../../components/ui/PageSkeleton';
import { errorMessage } from '../../../components/shared/errorMessage';
import en from '../../../i18n/en.json';
import { Dialog } from '../components/Dialog';
import { ProjectFields } from '../components/ProjectFields';
import { projectSchema, type FieldName } from '../schema';
import type { Project } from '../types';

const t = en.projects;

/** No documented field says who may read the report, so ask the server: it answers 403 if not. */
function ReportLink({ id }: { id: string }) {
  const report = useQuery({
    queryKey: ['similarity-access', id],
    queryFn: () => api<{ status: string }>(`/projects/${encodeURIComponent(id)}/similarity`),
    gcTime: 0,
  });
  return report.isSuccess ? <Link className={secondaryClass} to="similarity">{t.viewReport}</Link> : null;
}
// PATCH does not accept category or academic_year.
const editSchema = projectSchema.omit({ category: true, academic_year: true });
const editable: FieldName[] = ['title', 'abstract', 'problem_statement', 'objectives', 'description', 'keywords', 'technologies', 'visibility'];
const inviteSchema = z.object({ email: z.email(t.emailError) });

function Edit({ project, close }: { project: Project; close: () => void }) {
  const queries = useQueryClient();
  const form = useForm<z.infer<typeof editSchema>>({ resolver: zodResolver(editSchema), defaultValues: { ...project, description: project.description ?? '' } });
  const save = useMutation({
    mutationFn: (body: object) => api<Project>(`/projects/${project.id}`, { method: 'PATCH', body: JSON.stringify(body) }),
    onSuccess: async () => { await queries.invalidateQueries({ queryKey: keys.project(project.id) }); close(); },
    onError: (error) => {
      if (error instanceof ApiError) Object.entries(error.body.fields ?? {}).forEach(([name, message]) => {
        const known = editSchema.keyof().safeParse(name);
        if (known.success) form.setError(known.data, { message });
      });
    },
  });
  const { dirtyFields } = form.formState;
  return (
    <Dialog title={t.edit} onClose={close}>
      <FormProvider {...form}>
        <form noValidate className="flex flex-col gap-3" onSubmit={form.handleSubmit((values) =>
          save.mutate(Object.fromEntries(Object.entries(values).filter(([k]) => k in dirtyFields))))}>
          <ProjectFields names={editable} />
          {save.isError && <Banner tone="error">{errorMessage(save.error)}</Banner>}
          <SubmitButton sending={save.isPending}>{t.save}</SubmitButton>
          <button type="button" className={linkClass} onClick={close}>{t.cancel}</button>
        </form>
      </FormProvider>
    </Dialog>
  );
}

function Invite({ id, close }: { id: string; close: () => void }) {
  const queries = useQueryClient();
  const { register, handleSubmit, formState: { errors } } = useForm({ resolver: zodResolver(inviteSchema), defaultValues: { email: '' } });
  const send = useMutation({
    mutationFn: (body: { email: string }) => api<void>(`/projects/${id}/invitations`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => queries.invalidateQueries({ queryKey: keys.project(id) }),
  });
  const conflict = send.error instanceof ApiError && send.error.status === 409;
  return (
    <Dialog title={t.invite} onClose={close}>
      <form noValidate className="flex flex-col gap-3" onSubmit={handleSubmit((v) => send.mutate(v))}>
        <Field label={t.email} type="email" error={errors.email?.message} {...register('email')} />
        {send.isError && <Banner tone="error">{conflict ? t.conflict : errorMessage(send.error)}</Banner>}
        {send.isSuccess && <Banner tone="success">{t.invited}</Banner>}
        <SubmitButton sending={send.isPending}>{t.inviteSend}</SubmitButton>
        <button type="button" className={linkClass} onClick={close}>{t.cancel}</button>
      </form>
    </Dialog>
  );
}

export default function ProjectDetailPage() {
  const { id = '' } = useParams();
  const [open, setOpen] = useState<'edit' | 'invite' | null>(null);
  const query = useQuery({ queryKey: keys.project(id), queryFn: () => api<Project>(`/projects/${encodeURIComponent(id)}`) });
  if (query.isPending) return <PageSkeleton />;
  if (query.isError) {
    const error = query.error instanceof ApiError ? query.error : null;
    if (error?.status === 404) return <h1 className="text-2xl font-bold">{en.notFound}</h1>;
    if (error?.status === 403) return <p role="alert">{en.noAccess}</p>;
    return <ErrorState correlationId={error?.body.correlation_id} onRetry={() => void query.refetch()} />;
  }
  const p = query.data;
  const can = (action: string) => p.allowed_actions.includes(action);
  const close = () => setOpen(null);
  // DECISION: no action names are documented for these links; show them when the server returns the team.
  const member = Boolean(p.members?.length);
  return (
    <article className="flex flex-col gap-4 break-words">
      <h1 className="text-2xl font-bold">{p.title}</h1>
      <p className="flex flex-wrap gap-2 text-sm">
        <span className="rounded-lg border border-border px-2">● {t.states[p.state]}</span>
        {p.visibility && <span className="rounded-lg border border-border px-2">{t.visibilities[p.visibility]}</span>}
      </p>
      {(['abstract', 'problem_statement', 'objectives'] as const).map((name) => p[name] && (
        <section key={name}><h2 className="text-xl font-bold">{t[name]}</h2><p className="whitespace-pre-wrap">{p[name]}</p></section>
      ))}
      {p.members && (
        <section className="rounded-lg border border-border bg-surface p-4"><h2 className="text-xl font-bold">{t.team}</h2>
          <ul>{p.members.map((m, i) => <li key={i}>{m.full_name ?? t.member} ({t.roles[m.project_role]})</li>)}</ul>
        </section>
      )}
      <div className="flex flex-col gap-3">
        {member && <Link className={secondaryClass} to="lifecycle">{t.lifecycle}</Link>}
        {member && <Link className={secondaryClass} to="documents">{t.documents}</Link>}
        {member && !can('check_similarity') && <ReportLink id={p.id} />}
        {can('check_similarity') && <Link className={`flex items-center justify-center ${buttonClass}`} to="similarity">{t.check}</Link>}
        {can('edit') && <button type="button" className={secondaryClass} onClick={() => setOpen('edit')}>{t.edit}</button>}
        {can('invite') && <button type="button" className={secondaryClass} onClick={() => setOpen('invite')}>{t.invite}</button>}
      </div>
      {open === 'edit' && <Edit project={p} close={close} />}
      {open === 'invite' && <Invite id={p.id} close={close} />}
    </article>
  );
}
