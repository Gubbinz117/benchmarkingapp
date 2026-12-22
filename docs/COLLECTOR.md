# The collector and shared history

**The collector was built 2026-12-21**, as a separate stack: `deploy/collector-stack.yml`. Sharing the LGBF's
history was built the same day, and is off until `SHARE_HISTORY` is set.
The user doesn't want to keep the dev container running for ever, and wants new
installs to be able to start with historic data.

## Decision
A small, separate stack on the user's server collects, and GitHub hosts:
- **The collector** checks the sources daily, keeps every original, and drafts
  rule packs as pull requests. All its data is on the HDD. It answers only its owner's app ([NAMES.md](NAMES.md)).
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
- `deploy/collector.sh` replaces the image's start command: no web pages, only a signed API for its owner's app. `run_collector` runs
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
- For the shared history it makes and adds to releases tagged `history-<family>` only. The token's **Contents** permission covers it.
- **Every source follows the same steps** (user's rule, 2026-12-22; built for 0.9.6). The LGBF by `watch.py`; the
  other sources by `watch_tables.py`: each day the collector saves their files with the same finders as the app
  (`public.ingest`), reads every table with the newest pack and compares it with the version before its newest
  files. A renamed column (its figures the same in the rows both versions have) and a council's new spelling (every
  one of its figures the same) are settled by themselves; a new column nobody uses goes in `ignore`. A table that
  can't be read, new breakdown values or anything unproved wait for a person, on To settle and in a draft pull
  request, as for the LGBF. The draft must read the versions before exactly as the published pack does. Council
  spending's names stay on To settle (`review.py`).
- `COLLECT_SOURCES` (default `all`; `none`, or names) chooses which; the smoke test uses `ashe`, one small file.
- Its first run after 0.9.6 downloads every source's files once: about 1.4 GB, 1 GB of it the climate reports (the shared history allows 2 GB a source).

## Shared history, as built
- **To turn it on:** add `SHARE_HISTORY` = `lgbf,lfr` (or one of them) to the collector's stack. Each daily check then adds new versions.
  **Since 0.9.7 it's `all` by default** (user's choice, 2026-12-22): every source under the Open Government Licence;
  `none` stops it; sources in `share.OWN_TERMS` (the climate reports) are shared only when named. The Care
  Inspectorate's (`share.NEVER`) never are, even named: its files hold personal details that may have to be removed,
  and the app tells the collector its removal list over the link, so the collector blanks its own copies too.
  Since 0.9.6 any source's name can go there too (`lgbf,lfr,phs,ccr`, the names in `bronze/public.SOURCES`): a family is each
  source's own files, from its own hosts, spreadsheets, CSV and zip files only (`history.public_family`). A new install
  loads a source's history before that source's first download. Ask the user before the first upload of each.
- One release per family (`history-lgbf`), never marked "latest". It holds each original gzipped, named by source, time and
  checksum, and a numbered index with each file's date, address and checksum. Files are only ever added. A new index goes up
  after its files, and the last three are kept, so an install always finds a whole one.
- A file is shared if it differs from the last shared one, so a collector set up again carries on where the old one stopped.
- **Any install can load it:** a new one by itself before its first download, and any other when an administrator chooses
  **Get historic files** on the Data page. The versions it lacks take their place by date, and the amendments are worked out again
  (`Build.saved_up_to` shows when that's needed). So the order of versions is `ingested_at`, never the id: use `Snapshot.older()`.
- It's all or none: everything is fetched and checked first. If it fails, nothing changes and the page, or a notice, says why.
- There's no choice of how far back, unlike the first plan: the LGBF's files are small (about 1.6 MB for all six), and fewer
  clicks matter most. Reconsider for a large source.
- `HISTORY_REPO` names another repo, or `off`.
- The checksums prove a file arrived whole, not that it's genuine, so only the address's owner is trusted. Files are data and are
  never run.
- **It starts with what the collector has saved**, from 2026-12-21. Older versions of the LGBF files aren't known to exist anywhere.
- GitHub's limits: under 2 GiB a file, 1,000 files a release. Never commit the files to the repo.
- **Council spending (`lfr`) too**, after 0.8.0: the collector saves the LFR workbooks daily, whether or not they're shared (about 67 MB
  to start with; `COLLECT_SPENDING=false` stops it, as in the smoke test). The government's site keeps every year but replaces a corrected workbook, so earlier versions would be lost.
  Only workbooks are shared, not guidance: gov.scot's licence leaves out graphics such as logos. About 130 files to start with.
- Uploads pause a second each, as GitHub limits them, and one that was interrupted carries on where it stopped.

## Before publishing a source
- Its licence must allow it, and the source must be credited beside the files. The LGBF and gov.scot (checked 2026-12-21, "except for graphic assets") are Open Government Licence v3.0.
  The other sources' releases say Open Government Licence v3.0 unless `share.OWN_TERMS` says otherwise: the climate reports
  (published by the Sustainable Scotland Network, no licence stated) say "on the publisher's terms". Check a source's terms
  before asking the user to share it.
- Care Inspectorate: no licence is stated and the files can hold personal details. Leave it out unless both are settled.
- It's public and can't be recalled, so ask the user before the first upload of each source.

## Order
1. The collector, with the watcher only: built.
2. Publish the LGBF's history, then loading it at first set-up: built, waiting for `SHARE_HISTORY`.
3. Each later source as it's built: every source can be watched and shared since 0.9.6.
