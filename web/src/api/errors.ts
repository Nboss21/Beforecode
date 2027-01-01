/** TEMPORARY: replace the body type with the generated OpenAPI type. */
export interface ApiErrorBody {
  code: string;
  message: string;
  correlation_id: string;
  fields?: Record<string, string>;
}

/** `status` is client-side (0 = network failure); it is not part of the response body. */
export class ApiError extends Error {
  constructor(readonly status: number, readonly body: ApiErrorBody) {
    super(body.message);
  }
}
