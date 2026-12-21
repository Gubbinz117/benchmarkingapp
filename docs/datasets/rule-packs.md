# Rule packs: each source's transform rules, released separately

The user's idea, 2026-12-18. **Agreed direction, not built.** For complex sources that change each year, LFR first.

A **rule pack** is a data file saying how to read one source: for each year, which file, line and service holds what,
its lasting identity, the reason for each change, breaks in the series, and the checks to pass. The app
holds the engine that follows it. A new year then needs a new pack, not a new app version or a redeploy.

## Rules, never code
- Packs are JSON, checked against a strict schema. **Never download or run code, formulas, templates or SQL**: anyone who
  could change a pack could then run programs on the user's server.
- **The engine is the building-block engine of [TRANSFORMS.md](../TRANSFORMS.md)**, so packs and people's flows share it.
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

## Telling the user there's work to do
Asked for by the user on 2026-12-18. The daily check sends **one** notification when something needs doing:

| When | Message |
|---|---|
| A new blank form or guidance is out (LFR: about July) | "The 2026-27 form is out. Ask Claude to prepare its rules." |
| The form or guidance is reissued | The same, saying it changed |
| Still no rules a month before the figures are expected (LFR: early January) | Reminder |
| New figures don't fit the rules, or fail the checks | "2026-27 needs a look. Your current figures haven't changed." |
| New figures loaded | "2026-27 is in." |
| A source's page can't be read for 7 days | "Can't check for new files." Otherwise silence looks like no news |

- Always shown on the home page for administrators, with the exact words to send Claude. That needs no set-up.
- **Phone: ntfy** (agreed by the user on 2026-12-18). Free app, no account, one web request from the app, so no extra container.
  Set by the administrator in the app, with a "Send a test" button. Off until set.
- The ntfy topic works like a password: make a long random one, store it as a secret, and never log it. Messages go through
  someone else's server, so they name only the source and year: no people, councils, figures or address.
- Record each notice so it's sent once, retry if sending fails, and never let a failure stop the daily check.
- The same route could later report failed backups.

## Which sources
Worth it where layouts change: LFR, the Care Inspectorate and probably the school workbooks. Not for stable
APIs such as PHS. Decide for each as it's studied.
