# Contributing to BeforeCode

## Branch Naming
Create a branch from `main` for every task:
- `feat/BE-02-auth-register`
- `fix/BE-05-search-filter`
- `chore/ci-setup`

Never push directly to `main`.

## Commit Message Format (Conventional Commits)
CI enforces the following format on all commits:

```text
<type>(<scope>): <short description>
```

### Allowed Types
- `feat`: New feature or endpoint (e.g., `feat(projects): add project registration endpoint`)
- `fix`: Bug fix (e.g., `fix(lifecycle): require reason on phase return`)
- `test`: Adding or updating tests (e.g., `test(projects): add BT-09 private visibility test`)
- `refactor`: Code restructuring without behaviour change
- `docs`: Documentation or OpenAPI contract updates
- `ci`: CI/CD workflow changes
- `chore`: Dependencies, Docker, tooling, or configuration

### Common Scopes
`core`, `models`, `migrations`, `identity`, `projects`, `lifecycle`, `documents`, `similarity`, `provenance`, `nlp`, `api`, `web`, `docker`

## Pull Request Rules
1. Open a Pull Request into `main` and fill out the PR checklist.
2. All CI checks (`api`, `web` when present, `secrets`, `commit-lint`) must pass.
3. At least 1 reviewer approval is required before merging.
