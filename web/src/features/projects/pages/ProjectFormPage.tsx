import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { FormProvider, useForm } from 'react-hook-form';
import { Link, useBlocker } from 'react-router-dom';
import { api } from '../../../api/client';
import { ApiError } from '../../../api/errors';
import { Banner, buttonClass, linkClass, SubmitButton } from '../../../components/shared/form';
import { errorMessage } from '../../../components/shared/errorMessage';
import en from '../../../i18n/en.json';
import { Dialog } from '../components/Dialog';
import { ProjectFields } from '../components/ProjectFields';
import { projectSchema, steps, type ProjectInput } from '../schema';
import type { Project } from '../types';

const t = en.projects;
const DRAFT = 'project-draft';

function loadDraft(): Partial<ProjectInput> {
  try {
    const saved: Partial<ProjectInput> = JSON.parse(sessionStorage.getItem(DRAFT) ?? '{}');
    return saved;
  } catch {
    return {};
  }
}

export default function ProjectFormPage() {
  const [step, setStep] = useState(0);
  const [draft] = useState(loadDraft);
  const sending = useRef(false);
  const queries = useQueryClient();
  const form = useForm<ProjectInput>({
    resolver: zodResolver(projectSchema),
    defaultValues: { title: '', abstract: '', keywords: [], problem_statement: '', objectives: '', description: '', technologies: [], ...draft },
  });
  const { subscribe } = form;
  const [dirty, setDirty] = useState(Object.keys(draft).length > 0);
  useEffect(() => {
    return subscribe({
      formState: { values: true },
      callback: ({ values }) => {
        sessionStorage.setItem(DRAFT, JSON.stringify(values));
        setDirty(true);
      },
    });
  }, [subscribe]);

  const create = useMutation({
    mutationFn: (body: ProjectInput) => api<Project>('/projects', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => {
      sessionStorage.removeItem(DRAFT);
      setDirty(false);
      void queries.invalidateQueries({ queryKey: ['projects'] });
    },
    onError: (error) => {
      if (!(error instanceof ApiError) || error.status !== 400) return;
      const fields = error.body.fields ?? {};
      steps.flat().forEach((name) => {
        const message = fields[name];
        if (message) form.setError(name, { message });
      });
      const first = steps.findIndex((group) => group.some((name) => fields[name]));
      if (first >= 0) setStep(first);
    },
    onSettled: () => { sending.current = false; },
  });

  const blocker = useBlocker(dirty && !create.isSuccess);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const send = (e: FormEvent) => form.handleSubmit((values) => {
    if (sending.current) return;
    sending.current = true;
    create.mutate(values);
  })(e);
  const next = async () => {
    if (await form.trigger(steps[step], { shouldFocus: true })) setStep(step + 1);
  };

  if (create.isSuccess) {
    return (
      <div role="status" className="mx-auto max-w-[560px]">
        <h1 className="text-2xl font-bold">{t.created}</h1>
        {create.data.allowed_actions.includes('check_similarity') && <Link to={`/projects/${create.data.id}/similarity`} className={linkClass}>{t.check}</Link>}
        <Link to={`/projects/${create.data.id}`} className={linkClass}>{t.view}</Link>
      </div>
    );
  }
  const forbidden = create.error instanceof ApiError && create.error.status === 403;
  return (
    <div className="mx-auto flex max-w-[560px] flex-col gap-4">
      <h1 className="text-2xl font-bold">{t.newTitle}</h1>
      <p aria-live="polite">{t.step} {step + 1} / 3</p>
      <h2 className="text-xl font-bold">{t.steps[step]}</h2>
      <progress value={step + 1} max={3} aria-label={t.step} className="w-full" />
      <FormProvider {...form}>
        <form noValidate onSubmit={(e) => { if (step < 2) { e.preventDefault(); void next(); } else void send(e); }}>
          <fieldset disabled={create.isPending} className="flex flex-col gap-4">
            <ProjectFields key={step} names={steps[step]} />
            {create.isError && <Banner tone="error">{forbidden ? t.affiliation : errorMessage(create.error)}</Banner>}
            {step > 0 && <button type="button" className="min-h-11 rounded-lg border border-border" onClick={() => setStep(step - 1)}>{t.back}</button>}
            {step < 2 ? <button key="next" type="submit" className={buttonClass}>{t.next}</button>
              : <SubmitButton sending={create.isPending}>{t.submit}</SubmitButton>}
          </fieldset>
        </form>
      </FormProvider>
      {blocker.state === 'blocked' && (
        <Dialog title={t.leave} onClose={() => blocker.reset()}>
          <p>{t.leaveBody}</p>
          <button type="button" className={buttonClass} onClick={() => blocker.reset()}>{t.stay}</button>
          <button type="button" className={linkClass} onClick={() => blocker.proceed()}>{t.leaveConfirm}</button>
        </Dialog>
      )}
    </div>
  );
}
