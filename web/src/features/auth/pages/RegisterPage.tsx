import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { Link, useLocation } from 'react-router-dom';
import type { z } from 'zod';
import { api } from '../../../api/client';
import { ApiError } from '../../../api/errors';
import en from '../../../i18n/en.json';
import { AuthLayout, Banner, Field, secondaryClass, SubmitButton } from '../components/AuthUi';
import { ResendForm } from '../components/ResendForm';
import { errorMessage } from '../../../components/shared/errorMessage';
import { registerSchema } from '../schemas';

type Values = z.infer<typeof registerSchema>;
const t = en.auth;
const names = ['full_name', 'email', 'password'] as const;

export default function RegisterPage() {
  const { state } = useLocation();
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({ resolver: zodResolver(registerSchema), mode: 'onTouched' });
  const create = useMutation({
    mutationFn: (body: Values) => api<void>('/auth/register', { method: 'POST', body: JSON.stringify(body) }),
    onError: (error) => {
      if (error instanceof ApiError && error.status === 400) {
        names.forEach((name) => {
          const message = error.body.fields?.[name];
          if (message) setError(name, { message });
        });
      }
    },
  });

  if (create.isSuccess) {
    return (
      <AuthLayout title={t.checkInbox}>
        <p>{t.sentTo} <strong className="break-all">{create.variables.email}</strong></p>
        <ResendForm email={create.variables.email} />
        <Link to="/login" state={state} className={secondaryClass}>{t.toSignIn}</Link>
      </AuthLayout>
    );
  }
  const hasFieldErrors = create.error instanceof ApiError && create.error.status === 400 && names.some((n) => errors[n]);
  return (
    <AuthLayout title={t.signUp}>
      <form noValidate onSubmit={handleSubmit((v) => create.mutate(v))}>
        <fieldset disabled={create.isPending} className="flex flex-col gap-4">
          <Field label={t.fullName} autoComplete="name" autoFocus placeholder="Abebe Kebede" error={errors.full_name?.message} {...register('full_name')} />
          <Field label={t.astuEmail} type="email" autoComplete="email" placeholder="name@astu.edu.et" error={errors.email?.message} {...register('email')} />
          <Field label={t.password} type="password" autoComplete="new-password" hint={t.passwordRule} error={errors.password?.message} {...register('password')} />
          <p className="text-sm text-muted">{t.privacy}</p>
          {create.isError && !hasFieldErrors && <Banner tone="error">{errorMessage(create.error)}</Banner>}
          <SubmitButton sending={create.isPending}>{t.create}</SubmitButton>
        </fieldset>
      </form>
      <Link to="/login" state={state} className={secondaryClass}>{t.haveAccount}</Link>
    </AuthLayout>
  );
}
