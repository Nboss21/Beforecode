import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, restoreSession, setSessionExpiredHandler, setToken } from '../../api/client';
import { keys } from '../../api/keys';

/** TEMPORARY: only the documented `roles`. Replace with the generated User type. */
export interface User { roles: string[] }

interface Auth {
  user: User | null;
  loading: boolean;
  /** Session could not be checked (offline, 429, 5xx). */
  unavailable: boolean;
  retry: () => void;
  /** False after sign-out, or when a different user signs in. */
  resume: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const OWNER = 'draft-owner';
const DRAFT = 'project-draft';
const fingerprint = (text: string) => String([...text].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0, 2166136261));
const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error('useAuth needs AuthProvider');
  return auth;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [unavailable, setUnavailable] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [resume, setResume] = useState(true);
  const queries = useQueryClient();
  const fetchMe = useCallback(
    () => queries.fetchQuery({ queryKey: keys.me, queryFn: () => api<User>('/me'), staleTime: 300_000 }),
    [queries],
  );
  const clear = useCallback(() => {
    setToken(null);
    setUser(null);
    queries.clear();
  }, [queries]);

  useEffect(() => {
    setSessionExpiredHandler(clear);
    restoreSession()
      .then(async (ok) => { if (ok) setUser(await fetchMe()); })
      .catch(() => setUnavailable(true))
      .finally(() => setLoading(false));
  }, [clear, fetchMe, attempt]);
  const retry = () => { setUnavailable(false); setLoading(true); setAttempt((n) => n + 1); };

  const login = async (email: string, password: string) => {
    const token = await api<{ access_token: string }>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
    setToken(token.access_token);
    const owner = fingerprint(email.trim().toLowerCase());
    const previous = sessionStorage.getItem(OWNER);
    // Never hand one user's draft or last page to another.
    if (previous && previous !== owner) sessionStorage.removeItem(DRAFT);
    sessionStorage.setItem(OWNER, owner);
    setResume(!previous || previous === owner);
    setUnavailable(false);
    try {
      setUser(await fetchMe());
    } catch (error) {
      setToken(null);
      throw error;
    }
  };

  const logout = async () => {
    try {
      await api<void>('/auth/logout', { method: 'POST' });
    } catch {
      // Local sign-out must happen even if the server cannot be reached.
    } finally {
      sessionStorage.removeItem(DRAFT);
      sessionStorage.removeItem(OWNER);
      setResume(false);
      clear();
    }
  };

  return <AuthContext.Provider value={{ user, loading, unavailable, retry, resume, login, logout }}>{children}</AuthContext.Provider>;
}
