# benchmarkingapp

Collects Scotland's Local Government Benchmarking Framework (LGBF) data from the
Improvement Service's Spatial Hub, keeps every published version, gives it uniform
column names, records amended figures, and ranks councils on each indicator. Built with Django and SQLite. The data is published under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
It ships as one image, `ghcr.io/gubbinz117/benchmarkingapp`, run by
[`deploy/portainer-stack.yml`](deploy/portainer-stack.yml).

The app serves plain HTTP on port 8000. `/healthz` reports status and version. To open it to the
internet over HTTPS, follow [`docs/HTTPS.md`](docs/HTTPS.md).

## Settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | required | Long random string that signs sessions |
| `ALLOWED_HOSTS` | required in the stack | Addresses the app is opened at, comma-separated, without `http://` or port |
| `CSRF_TRUSTED_ORIGINS` | empty | Full HTTPS origins, e.g. `https://bench.example.com`. Only needed if the proxy changes the `Host` or uses an unusual port |
| `TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-Proto` and `X-Forwarded-For`. Enable only behind a proxy that sets them |
| `TAILSCALE` | `off` | Free HTTPS address through Tailscale, which runs in the same container: `private` for your own devices, `public` for anyone |
| `TAILSCALE_NAME` | `benchmarking` | First part of that address |
| `HTTPS_ONLY` | on if `TAILSCALE` is `public` | For the internet: redirect to HTTPS, secure cookies, HSTS, required two-step sign-in, and trust the proxy's headers |
| `REQUIRE_TWO_STEP` | same as `HTTPS_ONLY` | Make everyone use two-step sign-in |
| `PROXY_COUNT` | `1` | How many proxies a visit passes through, to find the visitor's own address |
| `SETUP_CODE` | empty | Asked for when creating the first account. Required for that with `HTTPS_ONLY` |
| `DEBUG` | `false` | Development only |
| `TZ` | `Europe/London` | Time zone |
| `INGEST_TIME` | `06:00` | When to check Spatial Hub each day, in `TZ` |
| `WEB_WORKERS`, `WEB_THREADS` | `2`, `4` | Web server processes, and threads in each |
| `NOTEBOOK_MEMORY_MB` | `768` | The most memory one flow run can use |
| `BACKUP_ON_START` | `true` | Back up the database before migrations on every start |
| `BACKUP_KEEP` | `10` | Number of backups made at start to keep |
| `BACKUP_DAILY` | `true` | Also back up the database every night, in a `daily` folder |
| `BACKUP_TIME` | `02:00` | When, in `TZ` |
| `BACKUP_DAILY_KEEP` | `14` | Number of nightly backups to keep (2 if the backup drive is missing) |
| `BACKUP_DIR` | empty (`/backups` in the stack) | Where the backup drive is mounted. Used only if it holds a `.devenv-backups` file; otherwise backups go to `backups` in the app's data folder (on the HDD with `DRIVE`), with a warning in the log |
| `BACKUP_NAME` | `benchmarkingapp` | This app's folder in `BACKUP_DIR` |
| `BACKUP_TARGET` | `/mnt/data/app-backups` | Stack only: the backup drive's folder on the server, mounted at `/backups`. The app's user (10001) must be able to write there |
| `DRIVE` | empty (`/drive` in the stack) | Where the HDD is mounted. When set, everything the app keeps (database, Tailscale's state, temporary files) goes in `benchmarkingapp/data` inside it, never the system SSD; the app waits for its `.devenv-backups` marker. An old `/data` volume's data is moved there once and checked (0.10.2); the stack's `/data` is now only memory |
| `APP_DATA_DIR` | `$DRIVE/benchmarkingapp/data` | Another folder on the HDD for the app's data, if wanted |
| `APP_DRIVE` | `/mnt/data/app-backups` | Stack only: the HDD's folder on the server, mounted at `/drive` |
| `LOG_MAX_SIZE`, `LOG_MAX_FILES` | `10m`, `3` | Stack only (both stacks): Docker's own copy of the container's log is on the SSD, so it's kept to these |
| `APP_URL` | empty | The address people open the app at, such as `https://bench.example.org`. Used for links in emails |
| `EMAIL_HOST` | empty | Your mail service's SMTP server. With `EMAIL_FROM` and `APP_URL`, turns on email ([docs/EMAIL.md](docs/EMAIL.md)) |
| `EMAIL_PORT` | `587` | Its port |
| `EMAIL_SECURITY` | `starttls` (`ssl` on port 465) | `starttls`, `ssl` or `none` |
| `EMAIL_HOST_USER` | empty | The mail account's username |
| `EMAIL_HOST_PASSWORD` | empty | Its password or app password. A secret: set it in Portainer only |
| `EMAIL_FROM` | empty | The address emails come from |
| `NTFY_URL` | empty | An ntfy topic for administrators' notices, such as `https://ntfy.sh/a-long-secret-name` |
| `NTFY_TOKEN` | empty | An ntfy access token, if the topic needs one. A secret |
| `PACKS_REPO` | `Gubbinz117/benchmarkingapp` | The public GitHub repo newer rule packs come from, checked daily without a token. `off` keeps the packs in the image |
| `COLLECTOR_URL` | | Only if you run your own collector: its address, such as `http://192.0.2.1:8889` ([docs/NAMES.md](docs/NAMES.md)). Others leave it empty |
| `COLLECTOR_KEY` | | **Secret.** With `COLLECTOR_URL`: the key your collector made. Copy it from its log |
| `HISTORY_REPO` | `Gubbinz117/benchmarkingapp` | Where the shared earlier versions of the published files come from ([docs/COLLECTOR.md](docs/COLLECTOR.md)). `off` hides them |
| `DATA_DIR` | `/data` | Data folder. Leave as is in the stack |
| `PORT` | `8000` | Port inside the container. Leave as is in the stack |
| `APP_PORT` | `8000` | Stack only: port on the server |
| `APP_MEM_LIMIT`, `APP_CPUS` | `2g`, `2` | Stack only: resource limits |

### The collector (optional)
A separate stack, `deploy/collector-stack.yml`, for whoever maintains the reading rules ([docs/COLLECTOR.md](docs/COLLECTOR.md)).
It uses `PACKS_REPO`, `NTFY_URL`, `NTFY_TOKEN` and `TZ` as above, and:

| Variable | Default | What it does |
|---|---|---|
| `GH_TOKEN` | required | A GitHub token for this repo only, to open pull requests and add to the shared history. The app never needs one |
| `SHARE_HISTORY` | `all` | Collector only. Sources whose every saved version is made public in the repo's releases: `all` (every source under the Open Government Licence), `none`, or names, comma separated: `lgbf`, `lfr` (council spending) or any other source's short name (`phs`, `ccr`, ... as in `bronze/public.py`). Sources with other terms (the climate reports, `ccr`) are shared only when named. It can't be recalled |
| `NEW_KEY` | | Collector only: any new word makes it a new key for the app, which must then be copied from its log again |
| `COLLECTOR_PORT` | `8889` | Collector only: the port on the server that the app reaches it on |
| `COLLECT_SOURCES` | `all` | Collector only. Which other sources it saves and watches for layout changes: `all`, `none`, or names such as `phs,ccr`. About 1.4 GB for all at the first check |
| `COLLECT_SPENDING` | `true` | Also save every version of the council spending workbooks, about 67 MB to start with. `false` stops it |
| `COLLECT_TIME` | `05:00` | When it checks each day |
| `COLLECTOR_DRIVE` | `/mnt/data/app-backups` | The HDD's folder on the server. It must hold the `.devenv-backups` marker |
| `BACKUP_KEEP` | `3` | Copies of its database to keep, one made at each start |
| `COLLECTOR_MEM_LIMIT`, `COLLECTOR_CPUS` | `1g`, `1` | Its limits |

## Notebooks

Each run is a separate process with a time and memory limit. It gets a copy of its owner's
silver tables and nothing else: the Linux kernel (Landlock and seccomp) blocks the network,
other files and starting programs. This needs an x86-64 server with Linux 6.2 or later.
Without that, notebooks refuse to run and the rest of the app still works.

## Reports

Pages are Jinja2 templates with CSS, written by the visual designer or by hand. Everything can be
done in the designer without code: values from the data, summaries and conditions are chosen from
menus. Templates are
filled in under the same limits as notebooks. Selenium and headless Chrome, both in the image,
then make the PDF. That process can only read system files and the finished page, scripts are
off, and nothing can load from the network. The report font is
[Open Sans](reports/static/reports/open-sans-OFL.txt), under the SIL Open Font License.

## API

`/api/odata/` is a read-only [OData 4](https://www.odata.org) service with each person's clean data
and the datasets their notebooks made, for Power BI, Excel and other programs. The **Connect** page
in the app makes tokens and explains how to use them. Programs send one as
`Authorization: Bearer TOKEN`, or as the password in Basic authentication. It supports `$select`,
`$filter`, `$orderby`, `$top`, `$skip` and `$count`, and gives JSON, XML or CSV (`$format`).

## Accounts

Everything except `/healthz` needs an account. The first visitor creates the administrator,
who adds everyone else under **People**. New passwords need at least 12 characters.

[django-allauth](https://allauth.org) handles signing in. After 5 wrong passwords or codes an
account is locked for 5 minutes, and an address gets 10 attempts a minute. Everyone can turn on
two-step sign-in (an authenticator app, with recovery codes) on their account page, and an
administrator can reset it. Sign-ins last a week. Failed ones are in the container's log.

If the only administrator is locked out, run `python manage.py changepassword <username>` or
`python manage.py reset_two_step <username>` in the container.

`silver/starting/lgbf_repo.csv` was copied from [SC-TPP/LGBF](https://github.com/SC-TPP/LGBF)
under the MIT licence in [`LICENSE-LGBF.txt`](silver/starting/LICENSE-LGBF.txt). So were the
map, icons and Stirling Council logo in `reports/pictures` and `reports/pictures.py`, and the
wording and layout of the ready-made report. The logo belongs to Stirling Council.

`APP_VERSION` is set when the image is built.
