# Configuration

RDM ships with a loopback-only Docker Compose configuration. Keep it on a trusted network or behind an authenticated proxy. `MDM_TRUSTED_HOSTS` checks hostnames; it is not authentication.

| Environment variable | Purpose |
| --- | --- |
| `MDM_DATA` | Catalog directory. The container uses `/data`. |
| `MDM_STORAGE_ROOT` | Download directory. The container uses `/magazines`. |
| `MDM_TRUSTED_HOSTS` | Optional comma-separated hostnames. The sample Compose file allows `localhost` and `127.0.0.1`. |
| `MDM_DAILY_SCAN` | Set to `off` to turn off the automatic scan. The default schedule is 3 a.m., 9 a.m., 3 p.m., and 9 p.m. U.S. Eastern time. |
| `MDM_OCR_PAGES` | Maximum pages to try for OCR on eligible public-domain PDFs; defaults to 20. |

Publisher cover URLs are preferred. A saved PDF can supply its first page as a cover if needed. Where neither is available, RDM shows a generated placeholder. There is no guarantee that catalog-only entries can be downloaded.

## Run without Docker

With Python 3.12:

~~~sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn --app-dir app app:app --host 127.0.0.1 --port 8080
~~~

Without explicit storage paths, the app creates `app/data/` and `app/magazines/`. Text OCR depends on available Tesseract language data.

## Run the tests

~~~sh
pip install -r requirements-dev.txt
MDM_DAILY_SCAN=off PYTHONPATH=app python -m unittest discover -s tests -v
~~~

## Moving an existing install to a Git checkout

Clone into a separate directory first. Check which named volumes the current container mounts at `/data` and `/magazines`, and keep its port and trusted-host settings. If changing Compose project names, explicitly reference the old volume names in an untracked Compose override. Back up both volumes, wait for scans and downloads to finish, and stop the old container before starting the replacement against its volumes. Never run both copies against the same live data.
