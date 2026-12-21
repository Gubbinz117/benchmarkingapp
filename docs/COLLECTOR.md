# The collector and shared history

**The collector was built 2026-12-21**, as a separate stack: `deploy/collector-stack.yml`. Sharing history isn't built.
The user doesn't want to keep the dev container running for ever, and wants new
installs to be able to start with historic data.

## Decision
A small, separate stack on the user's server collects, and GitHub hosts:
- **The collector** checks the sources daily, keeps every original, and drafts
  rule packs as pull requests. All its data is on the HDD. It listens on no port.
- **GitHub releases** hold the shared history, so nobody connects to the user's server and it can be switched off.
- **Claude isn't part of it.** When a draft "needs Claude", a dev container is made from the repo, then removed.

Not chosen: serving the history from the collector (it would be reachable by strangers while holding a token that can
write to the repo), sharing from someone's live app, and running the checks on GitHub (the user prefers their server).

## Setting it up
Only the person who maintains the rules needs this.
1. **A GitHub token.** GitHub → your picture → **Settings** → **Developer settings** → **Personal access tokens** →
   **Fine-grained tokens** → **Generate new token**. Under **Repository access** choose **Only select repositories** and
   pick `benchmarkingapp`. Under **Permissions**, set **Contents** and **Pull requests** to **Read and write**. Note when
   it expires: the collector needs a new one then.
2. **A stack.** Portainer → **Stacks** → **Add stack**, name it `benchmarkingapp-collector`, choose **Repository**, and
   use the same repository address and `refs/heads/release` as the app, with the compose path
   `deploy/collector-stack.yml`.
3. Under **Environment variables**, add `GH_TOKEN` with the token, and `NTFY_URL` if you use ntfy. The rest are optional
   (`deploy/collector.env.example`). Press **Deploy the stack**.
4. In the container's log, "cover every file" means the first check went well.

It only needs updating when it says so ("The collector needs updating"), but it can follow each release.

## Collector, as built
- `deploy/collector.sh` replaces the image's start command: no web server and no port. `run_collector` runs
  `watch_sources --propose` once a day from `COLLECT_TIME` (05:00), and again 3 hours after a failure.
- **Everything is on the HDD**, in `/mnt/data/app-backups/benchmarkingapp-collector/data`. That folder is already writable
  and has the `.devenv-backups` marker, so without the drive the collector stops instead of filling the SSD.
  Copies of its database are made beside it at each start (3 kept). They're on the same disk, so they protect against a
  bad update, not a dead drive.
- It reads the newest pack from `main` on GitHub, even if its image is older. If it can't, it says it needs updating.
- `silver/github.py` talks to this repo on api.github.com only. The token can write to the whole repo, so the limits are
  in our code: `propose.py` creates or adds to `pack/...` branches and opens pull requests. It never forces, merges or tags.
- Never run `watch_sources` against the app's own database: it replaces the rule packs in use.
- Tested with a stand-in for GitHub, and read-only against the real one. Live on the user's server since
  2026-12-21, where GitHub accepted the token for reading. No real pull request has been opened yet, so its write
  permissions are unproven: if the first one fails with 403, check them.
- Publishing history later needs releases too: allow only tags named `history-<source>`.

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
1. The collector, with the watcher only: built.
2. Publish the LGBF's history, then loading it at first set-up.
3. Each later source as it's built.
