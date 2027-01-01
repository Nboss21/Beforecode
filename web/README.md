# BeforeCode frontend (FE-01 to FE-04)

```
npm ci
npm run dev        # http://localhost:5173
npm run typecheck && npm run lint && npm test && npm run build
```

## Modes
- **Mock:** put `VITE_MOCK=true` in `.env.local`, then restart `npm run dev`. The fake server lives in this browser's localStorage.
  - Ready-made account: `student@astu.example` / `Mock-Password-1` (development only). It owns the demo project.
  - Affiliation: only `@astu.edu.et` and `@astu.example` accounts may register projects or see ASTU-internal ones (mock assumption).
  - To register: sign up, then, while signed out, open `/verify?token=mock-verify:<your email in lower case>` (no email is sent), then sign in.
  - Use one browser window and sign out between users: the fake server lives in that browser.
  - Reset: run `localStorage.removeItem('msw-db')` in the browser console and reload.
  - Limits: no lockout, rate limit or token expiry; similarity results are sample data; invitations can be sent but not accepted here.
- **Real backend:** remove `VITE_MOCK` or set it to `false`; `/api` is proxied to http://localhost:8000.
- `npm run preview` never uses mocks.

If `/api` requests reach the proxy in mock mode, reload the page and check that "Bypass for network" is off.

Types are temporary until `docs/openapi.yaml` exists.
