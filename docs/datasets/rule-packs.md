# Rule packs: each source's transform rules, released separately

The user's idea, 2026-12-18. **Agreed direction, not built.** For complex sources that change each year, LFR first.

A **rule pack** is a data file saying how to read one source: for each year, which file, line and service holds what,
its lasting identity, the reason for each change, breaks in the series, and the checks to pass. The app
holds the engine that follows it. A new year then needs a new pack, not a new app version or a redeploy.

## Rules, never code
- Packs are JSON, checked against a strict schema. **Never download or run code, formulas, templates or SQL**: anyone who
  could change a pack could then run programs on the user's server.
- A pack may only use steps the engine knows: pick, rename, add, subtract, group, mark a break. A new kind of step needs
  an app release. Expect that for big redesigns, rarely for a normal year.

## What a pack says
- Source, pack version, **years covered**, and for each year: *ready* (checked against real figures) or *prepared*
  (made from the blank form).
- The lowest engine version it needs. An app too old for it keeps its current pack and says an app update is needed.

## Publishing
- Packs live in this repo under `packs/lfr/`, tested by replaying every year and rebuilding the LGBF figures.
- Each is a GitHub release with its own tag, such as `pack-lfr-2025.1`. It must never match the app's `v*` tags or
  be marked as the latest release.
- **Published only when the user says so**, like app releases. Never change one once published: release a new number.

## In the app
1. The image includes the newest pack at build time, so a new install, or one without internet, still works.
2. The daily check looks for a newer pack for each source. The repo is public, so no token is needed, and nothing about the
   user is sent.
3. Check the checksum, schema, source and engine version. Refuse the pack if any is wrong.
4. Rebuild silver **beside** the current tables and run the checks. Only swap if they pass, otherwise keep the last good data.
5. If figures for years already loaded would change, show an administrator the differences and wait. A pack that
   only adds a year applies by itself.
6. Keep old packs, so an administrator can go back with one click.

The Data page shows for each source: "Rules 2025.1, covers 2017-18 to 2025-26", and "2026-27 is out, waiting for rules"
when files are newer than the pack. Those files are kept in bronze and left out of silver.

Choices made by the user on the mapping page still win over a pack. Show where they differ.

## Which sources
Worth it where layouts change: LFR, the Care Inspectorate and probably the school workbooks. Not for stable
APIs such as PHS. Decide for each as it's studied.
