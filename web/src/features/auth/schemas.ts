import { z } from 'zod';
import en from '../../i18n/en.json';

const t = en.auth;
export const emailSchema = z.object({ email: z.email(t.emailError) });
export const registerSchema = emailSchema.extend({
  full_name: z.string().trim().min(2, t.nameError).max(100, t.nameError),
  password: z.string().min(10, t.passwordError),
});
export const loginSchema = z.object({
  email: z.email(t.emailError),
  password: z.string().min(1, t.required),
});
