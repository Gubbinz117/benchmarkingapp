# Handover

## Current state (2026-12-17)
- 0.1.0 (released) is a starter app: home page, `/healthz`, SQLite, backup before migrations.
- On `main`, not released: bronze and silver layers for LGBF data, and the mapping page.
- 0.1.0 is live in Portainer. Its health check was confirmed from the dev container.
- Purpose: an app for LGBF data, which compares Scotland's 32 councils. Reference (read-only, don't
  copy code without asking): https://github.com/SC-TPP/LGBF, cloned to `/workspace/_ref/LGBF`.

## Decisions
- **Starter app first:** the repo was empty when the first release was requested, and
  the user chose a minimal app to prove the release path.
- **Django + SQLite, no login:** no auth app is installed. If accounts are needed, add a
  custom user model before the first auth migration.
- **Images are published by GitHub Actions:** the dev container has no registry credentials.
- **`ALLOWED_HOSTS` is required in the stack**, so a missing value fails with a clear
  message rather than a "Bad Request" page.

- **Medallion layers:** bronze keeps each published file whole (original bytes and every row
  as text) whenever its content changes, compared per file by SHA-256. The user expects the
  source to rename, add and remove columns, and it does: three layouts were seen in 2026.
- **Silver holds only the latest version**, because it can be rebuilt from bronze.
- **Guessed mappings are used at once but flagged.** Files missing a key column are refused,
  and the previous silver data stays.
- **Extra columns** kept on the mapping page go in each silver row's `extra` JSON as text.
- **Left out:** the dataset's CPOP files, which belong to a different framework.

- **Fluent UI look in plain CSS** (user's request, with a sidebar): Fluent 2 values and icons
  in `core/static/core/app.css`, so there's no JavaScript build step.

## Things to know
- Real-terms figures for every year change when prices are rebased.
- Numerators and denominators are as published, often in thousands. The LGBF repo applies
  multipliers; silver doesn't yet.
- There's no login, so anyone who can open the app can change the mapping.
- Every database backup is a full copy, so `/data/backups` grows with bronze.
- The user says automatic redeploy needs Portainer Business, so each release needs
  **Pull and redeploy** on the stack.

## One-time release setup (done; needed again only if the repo or server is rebuilt)
- `production` environment limited to the `main` branch, holding the
  `RELEASE_DEPLOY_KEY` secret (required reviewer is an optional extra gate)
- `GH_TOKEN` with Actions: Read and write, so Claude can start the promote workflow
- matching deploy key with write access
- ruleset protecting `release`, with deploy keys as the only bypass
- Portainer Repository stack on `refs/heads/release`

## Next steps
1. Release 0.2.0 when the user asks, and confirm the first ingest on the server.
2. Gold layer: ranks, averages and trends, then the council and indicator pages.
