# benchmarkingapp

Collects Scotland's Local Government Benchmarking Framework (LGBF) data from the
Improvement Service's Spatial Hub, keeps every published version, gives it uniform
column names, records amended figures, and ranks councils on each indicator. Built with Django and SQLite. The data is published under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
It ships as one image, `ghcr.io/gubbinz117/benchmarkingapp`, run by
[`deploy/portainer-stack.yml`](deploy/portainer-stack.yml).

The app serves plain HTTP on port 8000. `/healthz` reports status and version.

## Settings

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | required | Long random string that signs sessions |
| `ALLOWED_HOSTS` | required in the stack | Addresses the app is opened at, comma-separated, without `http://` or port |
| `CSRF_TRUSTED_ORIGINS` | empty | Full HTTPS origins when behind a proxy, e.g. `https://bench.example.com` |
| `TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-Proto`. Enable only behind a proxy that sets it |
| `DEBUG` | `false` | Development only |
| `TZ` | `Europe/London` | Time zone |
| `INGEST_TIME` | `06:00` | When to check Spatial Hub each day, in `TZ` |
| `WEB_WORKERS`, `WEB_THREADS` | `2`, `4` | Web server processes, and threads in each |
| `NOTEBOOK_MEMORY_MB` | `768` | The most memory one notebook run can use |
| `BACKUP_ON_START` | `true` | Back up the database before migrations on every start |
| `BACKUP_KEEP` | `10` | Number of backups to keep in `/data/backups` |
| `DATA_DIR` | `/data` | Data folder. Leave as is in the stack |
| `PORT` | `8000` | Port inside the container. Leave as is in the stack |
| `APP_PORT` | `8000` | Stack only: port on the server |
| `APP_MEM_LIMIT`, `APP_CPUS` | `2g`, `2` | Stack only: resource limits |

## Notebooks

Each run is a separate process with a time and memory limit. It gets a copy of its owner's
silver tables and nothing else: the Linux kernel (Landlock and seccomp) blocks the network,
other files and starting programs. This needs an x86-64 server with Linux 6.2 or later.
Without that, notebooks refuse to run and the rest of the app still works.

## Reports

Pages are Jinja2 templates with CSS, written by the visual designer or by hand. Templates are
filled in under the same limits as notebooks. Selenium and headless Chrome, both in the image,
then make the PDF. That process can only read system files and the finished page, scripts are
off, and nothing can load from the network. The report font is
[Open Sans](reports/static/reports/open-sans-OFL.txt), under the SIL Open Font License.

## Accounts

Everything except `/healthz` needs an account. The first visitor creates the administrator,
who adds everyone else under **People**. If the only administrator forgets their password,
run `python manage.py changepassword <username>` in the container.

`silver/starting/lgbf_repo.csv` was copied from [SC-TPP/LGBF](https://github.com/SC-TPP/LGBF)
under the MIT licence in [`LICENSE-LGBF.txt`](silver/starting/LICENSE-LGBF.txt). So were the
map, icons and Stirling Council logo in `reports/pictures` and `reports/pictures.py`, and the
wording and layout of the ready-made report. The logo belongs to Stirling Council.

`APP_VERSION` is set when the image is built.
