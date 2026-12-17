# Changelog

## Unreleased

- **New:** the six LGBF files on Spatial Hub are downloaded when the app first starts,
  then checked once a day. When a file changes, all of it is saved with a date stamp.
  Earlier versions are never altered.
- **New:** clean data with the same column names whatever the source calls them.
  Renamed columns are recognised automatically, and guesses are flagged for checking.
- **New:** a sidebar and a Fluent UI look, in light and dark, on computer and phone.
- **New:** a mapping page for each dataset, to override the automatic choices, keep new
  columns, or accept that one has gone.
- **Try:** open a saved version to see its rows, then "Edit" next to a clean dataset.
- **Optional in Portainer:** `INGEST_TIME` sets the daily check time (default `06:00`).

## 0.1.0 (2026-12-17)

First release: a starter app that proves the path from GitHub to Portainer.

- **New:** a home page showing the version and whether the database works, and a
  health check at `/healthz`.
- **Try:** open the app and check that it says "Version 0.1.0" and "Working".
- **Set in Portainer:** `SECRET_KEY` and `ALLOWED_HOSTS` are required.
