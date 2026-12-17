# benchmarkingapp

Django 6.1 + SQLite, one image, one Portainer stack. Read `docs/HANDOVER.md` first.

- Set up: `.devenv/setup.sh`
- Test: `DEBUG=true uv run python manage.py test`
- Lint: `uv run ruff check . && uv run ruff format --check .`
- Dev server: `DEBUG=true ALLOWED_HOSTS=$DEV_HOST uv run python manage.py runserver 0.0.0.0:8000`
- Test the real image: `docker buildx build --builder devenv --target smoke --build-arg APP_VERSION=X.Y.Z .`
  (`deploy/smoke-test.sh` runs during the build, because `docker run` isn't available)

The repo is **public**: no secrets, LAN addresses or personal emails, including in commits.

## Releasing X.Y.Z
1. In one commit: set the tag in `deploy/portainer-stack.yml`, `version` in
   `pyproject.toml` (then `uv lock`), and update `CHANGELOG.md`, `docs/HANDOVER.md`
   and `deploy/stack.env.example`.
   The promote workflow needs the stack file **at the tag** to name that version.
2. Run the checks above. Push `main`, then tag `vX.Y.Z` and push the tag.
3. `release-image.yml` smoke-tests and publishes the image. Wait for it to pass.
4. Promote only when the user has asked in chat for that exact version to go live:
   `gh workflow run promote-release.yml -f version=X.Y.Z`, then `gh run watch`.
   "Make a release" means steps 1-3 only. Never push to `release` directly.
