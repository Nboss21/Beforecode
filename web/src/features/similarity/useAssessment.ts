import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { ApiError } from '../../api/errors';
import { keys } from '../../api/keys';
import type { Assessment } from './types';

export const isPending = (status?: string) => status === 'queued' || status === 'running';

/** `null` means never run: a 404 here, while the project itself loads. */
export function useAssessment(id: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.similarity(id),
    queryFn: async () => {
      try {
        return await api<Assessment>(`/projects/${encodeURIComponent(id)}/similarity`);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
    enabled,
    staleTime: 0,
    refetchInterval: (query) => (isPending(query.state.data?.status) ? 2000 : false),
  });
}
