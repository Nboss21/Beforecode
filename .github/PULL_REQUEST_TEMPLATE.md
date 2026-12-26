## Task
- Task ID (e.g., `BE-04`, `FE-03`):

## Summary
-

## Backend PR Checklist
- [ ] Permission check added and tested (`401` / `403` / `404`)
- [ ] Input validation limits enforced (`400` with `fields`)
- [ ] Multi-row writes wrapped in one transaction (`with db.begin():`)
- [ ] Alembic migration included (if schema changed)
- [ ] `openapi.yaml` matches endpoint contract
- [ ] No raw string SQL
- [ ] `ruff check` and `pytest` pass locally
