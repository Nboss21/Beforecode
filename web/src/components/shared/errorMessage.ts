import { ApiError } from '../../api/errors';
import en from '../../i18n/en.json';

/** Uses only the HTTP status: no authentication error codes are documented. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return en.auth.tooMany;
    if (error.status === 0) return en.auth.offline;
    if (error.body.correlation_id) return `${en.error} ${en.reference}: ${error.body.correlation_id}`;
  }
  return en.error;
}
