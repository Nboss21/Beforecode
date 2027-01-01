import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../../../api/client';
import { ApiError } from '../../../api/errors';
import en from '../../../i18n/en.json';
import { AuthLayout, Banner, buttonClass, linkClass } from '../components/AuthUi';
import { ResendForm } from '../components/ResendForm';
import { errorMessage } from '../../../components/shared/errorMessage';

const t = en.auth;

export default function VerifyPage() {
  const token = useSearchParams()[0].get('token');
  // A cached query sends one request per token, including under Strict Mode.
  const check = useQuery({
    queryKey: ['verify-email', token],
    queryFn: async () => {
      await api<void>('/auth/verify-email', { method: 'POST', body: JSON.stringify({ token }) });
      return true;
    },
    enabled: Boolean(token),
    staleTime: Infinity, gcTime: Infinity, retry: false,
    retryOnMount: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  const bad = check.error instanceof ApiError && check.error.status === 400;
  return (
    <AuthLayout title={t.verify}>
      {!token && <><p>{t.noToken}</p><ResendForm /></>}
      {token && check.isFetching && <p role="status">{t.checking}</p>}
      {check.isSuccess && <><Banner tone="success">{t.verified}</Banner><p>{t.affiliation}</p><Link to="/login" className={`flex items-center justify-center ${buttonClass}`}>{t.continue}</Link></>}
      {bad && <><Banner tone="error">{t.badLink}</Banner><ResendForm /></>}
      {check.isError && !bad && !check.isFetching && (
        <>
          <Banner tone="error">{errorMessage(check.error)}</Banner>
          <button type="button" onClick={() => void check.refetch()} className={buttonClass}>{en.retry}</button>
        </>
      )}
      {!check.isSuccess && <Link to="/login" className={linkClass}>{t.toSignIn}</Link>}
    </AuthLayout>
  );
}
