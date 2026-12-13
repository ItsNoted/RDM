# Configuration

RDM ships with a loopback-only Docker Compose configuration. Keep it on a trusted network or behind an authenticated proxy. `MDM_TRUSTED_HOSTS` checks hostnames; it is not authentication.

| Environment variable | Purpose |
| --- | --- |
| `MDM_DATA` | Catalog directory. The container uses `/data`. |
| `RDM_MAGAZINES_DIR` | Absolute path on the Docker host, used only with `compose.storage.yaml`. |
| `MDM_STORAGE_ROOT` | Download directory. The container uses `/magazines`. |
| `MDM_TRUSTED_HOSTS` | Optional comma-separated hostnames. The sample Compose file allows `localhost` and `127.0.0.1`. |
| `MDM_DAILY_SCAN` | Set to `off` to turn off the automatic scan. The default schedule is 3 a.m., 9 a.m., 3 p.m., and 9 p.m. U.S. Eastern time. |
| `MDM_OCR_PAGES` | Maximum pages to try for OCR on eligible public-domain PDFs; defaults to 20. |

Publisher cover URLs are preferred. A saved PDF can supply its first page as a cover if needed. Where neither is available, RDM shows a generated placeholder. There is no guarantee that catalog-only entries can be downloaded.

## Bind a host folder for PDFs

Create the destination folder on the machine running Docker. Confirm any NAS mount is actually mounted before you start RDM. Docker will refuse a missing folder instead of silently creating one. On Linux, grant the app’s container user (UID and GID `1000:1000`) write access via ownership or permissions on the host or NAS.

You can keep the path in a local, untracked `.env` file next to `compose.yaml`:

~~~dotenv
RDM_MAGAZINES_DIR="/mnt/media/My Magazines"
~~~

Run Compose with both files whenever you start or recreate the container with this option:

~~~sh
docker compose -f compose.yaml -f compose.storage.yaml up -d --build
~~~

The host directory is always mounted at `/magazines` inside the container. That keeps internal library paths stable. `/data` stays in the separate Docker volume.

### Moving existing PDFs to a host folder

1. Back up the current catalog and PDFs. Let scans and downloads finish, then stop the current container without removing it.
2. Copy the **contents** of its `/magazines` into the new host directory, keeping all publication and year folders intact. For the standard service name, `docker compose cp rdm:/magazines/. /path/to/new/folder/` copies from the stopped container.
3. Check the copied files and write permissions, then bring RDM back up using both Compose files. Verify that previously saved issues still open before removing any old storage.

Starting RDM with an empty host folder does not automatically migrate the old Docker volume. Never use `docker compose down -v` to switch folders.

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
