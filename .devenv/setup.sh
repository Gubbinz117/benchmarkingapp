#!/bin/sh
# Prepares a fresh dev container. Safe to re-run.
set -eu
cd "$(dirname "$0")/.."
# The repo is public: keep personal email addresses out of commits.
git config user.email "41050368+Gubbinz117@users.noreply.github.com"
mise trust -q mise.toml
mise install
mise exec -- uv sync --locked
mkdir -p data
DEBUG=true mise exec -- uv run python manage.py migrate --noinput
DEBUG=true mise exec -- uv run python manage.py createcachetable
