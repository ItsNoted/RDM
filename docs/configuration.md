# Configuration

RDM ships with a loopback-only Docker Compose configuration. Keep it on a trusted network or behind an authenticated proxy. `MDM_TRUSTED_HOSTS` checks hostnames; it is not authentication.

| Environment variable | Purpose |
| --- | --- |
| `RDM_INITIAL_PASSWORD` | Optional strong first-run password for `admin`. Only used before an account has been created. |
| `RDM_SECURE_COOKIE` | Set to `on` if HTTPS terminates at your reverse proxy and the app receives HTTP. |
| `MDM_DATA` | Catalog directory. The container uses `/data`. |
| `RDM_MAGAZINES_DIR` | Absolute path on the Docker host, used only with the magazine-only `compose.storage.yaml` override. |
| `MDM_STORAGE_ROOT` | Magazine download directory. The container uses `/magazines`. |
| `RDM_COMICS_ROOT` | Comic download directory. The container uses `/comics`. |
| `MDM_TRUSTED_HOSTS` | Optional comma-separated hostnames. The sample Compose file allows `localhost` and `127.0.0.1`. |
| `MDM_DAILY_SCAN` | Set to `off` to turn off the automatic scan. The default schedule is 3 a.m., 9 a.m., 3 p.m., and 9 p.m. U.S. Eastern time. |
| `MDM_OCR_PAGES` | Maximum pages to try for OCR on eligible public-domain PDFs; defaults to 20. |

Publisher cover URLs are preferred. A saved PDF can supply its first page as a cover if needed. Where neither is available, RDM shows a generated placeholder. There is no guarantee that catalog-only entries can be downloaded.

## Sign-in and passwords

- Default username and password: `admin` / `admin`, available through the localhost address only. The first successful login requires a replacement password of at least 12 characters. No API token is needed.
- For a new LAN or proxy install, put a strong `RDM_INITIAL_PASSWORD` in the untracked local `.env` before first launch. It is used once. Changing or removing the variable after account creation does not reset the account. Keep the file private and remove the variable from your runtime configuration after initialization.
- The password is stored as a salted hash in `auth.sqlite3` in the persistent `/data` volume. Back up that volume. Password changes sign out all other sessions. Go to **Settings → Account** to change your password or sign out.
- Use HTTPS for remote access, preserve the original Host header at the proxy, and enable `RDM_SECURE_COOKIE=on` if the proxy terminates HTTPS. Plain HTTP on untrusted networks does not protect your password in transit.

## Download concurrency

In **Settings → Downloads**, choose **Simultaneous downloads** and save the limit. RDM starts with one transfer at a time and supports up to three. New jobs enter the queue in the same order; several can finish in a different order. Pausing the queue or lowering the limit does not cancel downloads already under way. The limit is saved and applies without a restart.

## Bind host folders for magazines and comics

Create both folders on the machine running Docker, and confirm any NAS share is mounted first. The override refuses to create missing host folders. Each folder must be writable by the app’s container user (UID and GID `1000:1000` on Linux by default). Root-owned folders with restricted permissions need an ownership or permissions change for that user on the host or NAS. Limit changes to the two library folders, not the whole disk or NAS share.

Edit the two `source:` lines in `compose.bind.yaml` to use your own absolute paths. The examples are `/files/RDM/magazines` and `/files/RDM/comics`. Do not change the `target:` lines.

Use the same two files whenever you start or recreate this setup:

~~~sh
docker compose -f compose.yaml -f compose.bind.yaml up -d --build
~~~

The app still sees `/magazines` and `/comics`; the catalog, settings, and account still live in the separate `/data` volume. Existing magazine-only installs can keep using `compose.storage.yaml` with only `RDM_MAGAZINES_DIR` set. With no override, all three locations remain named Docker volumes.

### Moving an existing library to host folders

1. Back up the catalog and both libraries. Let active scans and downloads finish, then stop RDM without removing its container. Use the Compose files and project name your current install is already using.
2. Copy the contents of each existing library to its new folder, preserving the directory structure. If both libraries currently use the default Compose stack and the destination is empty:

   ~~~sh
   docker compose cp rdm:/magazines/. /files/RDM/magazines/
   docker compose cp rdm:/comics/. /files/RDM/comics/
   ~~~

   If one library already uses the intended host folder, leave it in place. Use an account with write access to the destination.
3. Check the copied files and their permissions, then start with `compose.yaml` and `compose.bind.yaml` under the same project name. Confirm that previously saved magazines and comics still open and keep the old volumes until you’ve verified the migration.

A new bind mount does not automatically copy or erase files in the old volume. Never use `docker compose down -v` to switch folders.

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

Clone into a separate directory first. Check the mounts at `/data`, `/magazines`, and `/comics`, and keep its port and trusted-host settings. If changing Compose project names, explicitly reference the old volume names in an untracked Compose override. Back up all three locations, wait for scans and downloads to finish, and stop the old container before starting the replacement against its volumes. Never run both copies against the same live data.
