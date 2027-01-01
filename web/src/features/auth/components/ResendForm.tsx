import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { api } from '../../../api/client';
import en from '../../../i18n/en.json';
import { errorMessage } from '../../../components/shared/errorMessage';
import { emailSchema } from '../schemas';
import { Banner, Field, SubmitButton } from './AuthUi';

export function ResendForm({ email = '' }: { email?: string }) {
  const { register, handleSubmit, formState: { errors } } = useForm({ resolver: zodResolver(emailSchema), defaultValues: { email } });
  const send = useMutation({
    mutationFn: (body: { email: string }) => api<void>('/auth/resend-verification', { method: 'POST', body: JSON.stringify(body) }),
  });
  return (
    <form noValidate onSubmit={handleSubmit((v) => send.mutate(v))} className="flex flex-col gap-3">
      <Field label={en.auth.email} type="email" autoComplete="email" error={errors.email?.message} {...register('email')} />
      {send.isError && <Banner tone="error">{errorMessage(send.error)}</Banner>}
      {send.isSuccess && <Banner tone="success">{en.auth.linkRequested}</Banner>}
      <SubmitButton sending={send.isPending}>{en.auth.sendLink}</SubmitButton>
    </form>
  );
}
