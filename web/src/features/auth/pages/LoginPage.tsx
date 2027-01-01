import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { Link, useLocation } from 'react-router-dom';
import type { z } from 'zod';
import { ApiError } from '../../../api/errors';
import en from '../../../i18n/en.json';
import { useAuth } from '../AuthContext';
import { AuthLayout, Banner, Field, linkClass, SubmitButton } from '../components/AuthUi';
import { errorMessage } from '../../../components/shared/errorMessage';
import { loginSchema } from '../schemas';

type Values = z.infer<typeof loginSchema>;
const t = en.auth;

export default function LoginPage() {
  const { login } = useAuth();
  const { state } = useLocation();
  const { register, handleSubmit, formState: { errors } } = useForm<Values>({ resolver: zodResolver(loginSchema) });
  // On success GuestOnly redirects to the originally requested page.
  const signIn = useMutation({ mutationFn: (v: Values) => login(v.email, v.password), gcTime: 0 });
  const wrong = signIn.error instanceof ApiError && signIn.error.status === 401;
  return (
    <AuthLayout title={t.signIn}>
      <form noValidate onSubmit={handleSubmit((v) => signIn.mutate(v))}>
        <fieldset disabled={signIn.isPending} className="flex flex-col gap-4">
          <Field label={t.email} type="email" autoComplete="email" autoFocus error={errors.email?.message} {...register('email')} />
          <Field label={t.password} type="password" autoComplete="current-password" error={errors.password?.message} {...register('password')} />
          {signIn.isError && <Banner tone="error">{wrong ? t.badCredentials : errorMessage(signIn.error)}</Banner>}
          <SubmitButton sending={signIn.isPending}>{t.signIn}</SubmitButton>
        </fieldset>
      </form>
      <Link to="/register" state={state} className={linkClass}>{t.noAccount}</Link>
      <Link to="/verify" state={state} className={linkClass}>{t.needLink}</Link>
    </AuthLayout>
  );
}
