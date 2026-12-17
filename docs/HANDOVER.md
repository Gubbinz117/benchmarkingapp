# Handover

## Current state (2026-12-17)
- 0.1.0 is a starter app: home page, `/healthz`, SQLite in `/data`, backup before migrations.
- It has no benchmarking features. What the app should benchmark is undecided.

## Decisions
- **Starter app first:** the repo was empty when the first release was requested, and
  the user chose a minimal app to prove the release path.
- **Django + SQLite, no login:** no auth app is installed. If accounts are needed, add a
  custom user model before the first auth migration.
- **Images are published by GitHub Actions:** the dev container has no registry credentials.
- **`ALLOWED_HOSTS` is required in the stack**, so a missing value fails with a clear
  message rather than a "Bad Request" page.

## One-time setup by the user (confirm before the first promotion)
- `production` environment limited to the `main` branch, holding the
  `RELEASE_DEPLOY_KEY` secret (required reviewer is an optional extra gate)
- `GH_TOKEN` with Actions: Read and write, so Claude can start the promote workflow
- matching deploy key with write access
- ruleset protecting `release`, with deploy keys as the only bypass
- Portainer Repository stack on `refs/heads/release`

## Next steps
1. Finish the setup above and promote 0.1.0.
2. Record the app's address in `.devenv/stack.env`.
3. Decide what the app benchmarks, then build 0.2.0.
