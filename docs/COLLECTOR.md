# The collector and shared history (plan)

**Agreed by the user 2026-12-21, not built.** They don't want to keep the dev container running for ever, and want new
installs to be able to start with historic data.

## Decision
A small, separate stack on the user's server collects, and GitHub hosts:
- **The collector** runs what `.devenv/watch.sh` runs today: it checks the sources daily, keeps every original, and drafts
  rule packs as pull requests. All its data is on the HDD. It listens on no port.
- **GitHub releases** hold the shared history, so nobody connects to the user's server and it can be switched off.
- **Claude isn't part of it.** When a draft "needs Claude", a dev container is made from the repo, then removed.

Not chosen: serving the history from the collector (it would be reachable by strangers while holding a token that can
write to the repo), sharing from someone's live app, and running the checks on GitHub (the user prefers their server).

## Collector
- The app's own image in a "collector" mode, from a pinned tag, with its own stack file. One service, as always. It must
  not start the web server, and the app's own stack must not change.
- It needs a GitHub token for this repo only (contents and pull requests), set in Portainer, and optionally `NTFY_URL`.
  Keep the limits of `silver/propose.py`: push only `pack/...`, never force, merge or tag. Publishing history needs
  releases as well, so allow only tags named `history-<source>`.
- Today's watcher runs the code on `main`. The collector runs its image's code, but must take the **newest packs** from
  GitHub, or it would draft a pack that's already merged.
- The image has no `git` or `gh`: use GitHub's API, or add them.
- Data goes to a folder on the HDD. It holds the master copy of the history, so it needs a backup of its own or
  acceptance that GitHub's copy is the second one.
- Once it's live, stop the dev container's watcher (`~/.devenv/on-start.sh`), so only one opens pull requests.

## Shared history
- **Original files only**, each with its date, address and checksum in a small index. An install works out the figures,
  amendments and rank changes itself, with the same checks as a download.
- One release per source, files split by year. GitHub's limits: under 2 GiB a file, 1,000 files a release. Never commit
  them to the repo.
- An install has a history address setting, with this repo's releases as the default, so it can move later.
- **At first set-up only**, before the first download: versions must be saved in order, because amendments compare each
  with the one before. The person picks the sources and how far back. Skipping it changes nothing.
- The index's checksums prove a file arrived whole, not that it's genuine, so only the address's owner is trusted. Files
  are data and are never run.
- Never mark these releases as "latest", or use a tag that matches the app's `v*`.

## Before publishing a source
- Its licence must allow it, and the source must be credited beside the files. The LGBF is Open Government Licence v3.0.
- Care Inspectorate: no licence is stated and the files can hold personal details. Leave it out unless both are settled.
- It's public and can't be recalled, so ask the user before the first upload of each source.

## Order
1. The collector, with the watcher only. This is what frees the user from the dev container.
2. Publish the LGBF's history, then loading it at first set-up.
3. Each later source as it's built.
