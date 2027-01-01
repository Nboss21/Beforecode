# BeforeCode Backend Deployment & Verification Guide

## 1. Environment Variables
Copy `.env.example` to `.env` (never commit `.env`):
- `DATABASE_URL`: Pooled application PostgreSQL connection string (using `bc_app` least-privilege role in production).
- `MIGRATION_DATABASE_URL`: Unpooled owner PostgreSQL connection string used by Alembic migrations and test cleanup.
- `JWT_SECRET`: Signing secret for access tokens (at least 32 random bytes).
- `ALLOWED_EMAIL_DOMAINS`: Comma-separated ASTU email domains (e.g. `astu.edu.et`).
- `APP_ORIGIN`: Allowed browser origin for cookie routes.
- `NLP_URL`: Internal NLP service URL (`http://nlp:8001` in Docker Compose).
- `SIMILARITY_THRESHOLD`: Default `0.75`.
- `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_NAME`: Used by `scripts/create_admin.py`.

## 2. Build & Start Local Stack
```bash
docker compose build api nlp
docker compose up -d db
```
Run migrations using `MIGRATION_DATABASE_URL` (preserves conditional `bc_app` role and grants):
```bash
cd api && .venv/bin/alembic upgrade head
```
Start the full backend stack (`db`, internal `nlp`, `api`):
```bash
docker compose up -d
```

## 3. Verify Health & Network Isolation
- Check container health:
  ```bash
  docker compose ps
  ```
- Verify `api` is reachable:
  ```bash
  curl -sf http://127.0.0.1:8000/api/v1/health
  ```
- Confirm `nlp` has **no** published host port (reachable only on the internal Compose network):
  ```bash
  docker compose port nlp 8001 || true
  ```

## 4. Admin & Seed Scripts
```bash
python3 scripts/create_admin.py
python3 scripts/seed.py
python3 scripts/admin.py grant-role lecturer@astu.edu.et supervisor
python3 scripts/admin.py assign-supervisor <PROJECT_UUID> lecturer@astu.edu.et
```

## 5. Disposable Local Tests
Automated tests always run against disposable local Docker `postgres:18` (never Neon):
```bash
docker compose up -d db --wait
cd api && .venv/bin/pytest --cov=app --cov-report=term-missing -v
```
