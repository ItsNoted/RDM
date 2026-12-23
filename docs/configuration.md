# Configuration

The root `compose.yaml` pulls the prebuilt image and publishes port 8080 on all interfaces for a trusted local network. The source-build alternative, `compose.build.yaml`, listens only on loopback. Keep RDM private or behind an HTTPS proxy. `MDM_TRUSTED_HOSTS` checks hostnames; it is not authentication.

| Environment variable | Purpose |
| --- | --- |
| `RDM_INITIAL_PASSWORD` | Optional strong first-run password for `admin`. Only used before an account has been created. |
| `RDM_GENERATE_INITIAL_PASSWORD` | When enabled on a fresh install, writes a unique initial password to `/data/first-run-password` and requires replacing it on first login. The main Compose and host-folder example both enable this by default. |
| `RDM_SECURE_COOKIE` | Set to `on` if HTTPS terminates at your reverse proxy and the app receives HTTP. |
| `MDM_DATA` | Catalog directory. The container uses `/data`. |
| `RDM_MAGAZINES_DIR` | Absolute path on the Docker host, used only with `compose.storage.yaml`. |
| `MDM_STORAGE_ROOT` | Magazine download directory. The container uses `/magazines`. |
| `RDM_COMICS_ROOT` | Comic download directory. The container uses `/comics`. |
| `MDM_TRUSTED_HOSTS` | Optional comma-separated hostnames. The source-build Compose file allows `localhost` and `127.0.0.1`. |
| `MDM_DAILY_SCAN` | Set to `off` to turn off the automatic scan. The default schedule is 3 a.m., 9 a.m., 3 p.m., and 9 p.m. U.S. Eastern time. |
| `MDM_OCR_PAGES` | Maximum pages to try for OCR on eligible public-domain PDFs; defaults to 20. |

Publisher cover URLs are preferred. A saved PDF can supply its first page as a cover if needed. Where neither is available, RDM shows a generated placeholder. There is no guarantee that catalog-only entries can be downloaded.

## Sign-in and passwords

- Fresh installs using the main Compose or host-folder example sign in as `admin`. Retrieve the generated initial password with `docker compose exec rdm cat /data/first-run-password`. It is not in the container logs. Replace it on first login; the file is then removed. No API token is needed.
- The `compose.build.yaml` source build retains the legacy `admin` / `admin` flow on localhost only. The first successful login requires a replacement password of at least 12 characters.
- The generated password is the default for a fresh prebuilt install. If you explicitly set a strong `RDM_INITIAL_PASSWORD` before first launch, the main Compose uses it instead. Changing or removing the variable after account creation does not reset the account. Keep your `.env` private and remove any initialization password from it afterward.
- The password is stored as a salted hash in `auth.sqlite3` in the persistent `/data` volume. Back up that volume. Password changes sign out all other sessions. Go to **Settings → Account** to change your password or sign out.
- Use HTTPS for remote access, preserve the original Host header at the proxy, and enable `RDM_SECURE_COOKIE=on` if the proxy terminates HTTPS. Plain HTTP on untrusted networks does not protect your password in transit.

## Download concurrency

In **Settings → Downloads**, choose **Simultaneous downloads** and save the limit. Set **Maximum file download size (MiB)** separately (default 2048 MiB, allowed range 1–16384 MiB). Both advertised PDF sizes and actual streamed bytes are checked; changes apply to newly started magazine PDF downloads. RDM starts with one transfer at a time and supports up to three. New jobs enter the queue in the same order; several can finish in a different order. Pausing the queue or lowering the limit does not cancel downloads already under way. The limit is saved and applies without a restart.

## Use host folders

For a **fresh install**, edit the paths on the left side of the four `volumes:` lines in [`examples/compose.yaml`](../examples/compose.yaml). The example uses `/files/RDM/data`, `/files/RDM/magazines`, `/files/RDM/comics`, and `/files/RDM/snapshots`. Leave the paths on the right side alone. Storage paths are configured in Compose rather than in the app Settings. The default Compose stack keeps snapshots in the existing data volume for safe upgrades. Use the optional snapshot bind mount shown in the main Compose, or uncomment the separate comics and snapshots bind options in `compose.storage.yaml` as needed.

Create new folders on the Docker host before starting RDM. Confirm any NAS share is mounted. With short Compose volume syntax, Docker can create missing host paths owned by root. The app’s container user (UID and GID `1000:1000` on Linux by default) needs write access to the chosen folders. Limit permissions changes to those folders, not the whole disk or NAS share. For new local folders at the example paths:

~~~sh
sudo install -d -m 0755 -o 1000 -g 1000 /files/RDM/data /files/RDM/magazines /files/RDM/comics /files/RDM/snapshots
~~~

Save the example as `compose.yaml`, then start it from the directory containing that file:

~~~sh
docker compose up -d
~~~

### Moving an existing library to host folders

Do not start an existing installation with an empty host folder mounted over `/data`. Keep the same Compose project name and the existing mount for `/data`, which contains the catalog, settings, and account.

1. Back up the catalog, both libraries, and any saved snapshots. Let active scans and downloads finish, then stop RDM without removing its container. Use the Compose files and project name your current install is already using.
2. Copy the contents of the existing libraries to their new folders, preserving the directory structure. For the default project and empty destination folders:

   ~~~sh
   docker compose cp rdm:/magazines/. /files/RDM/magazines/
   docker compose cp rdm:/comics/. /files/RDM/comics/
   # Only if saved snapshots exist and a separate snapshots mount is desired:
   docker compose cp rdm:/data/web-snapshots/. /files/RDM/snapshots/
   ~~~

   If one library already uses the intended host folder, leave it in place. Verify both destinations are writable by the app.
3. Add only the media mappings to your existing Compose service, leaving the existing `/data` mapping alone. If you use a local override, it can look like this:

   ~~~yaml
   services:
     rdm:
       volumes:
         - /files/RDM/magazines:/magazines
         - /files/RDM/comics:/comics
         - /files/RDM/snapshots:/data/web-snapshots # optional; copy existing snapshots first
   ~~~

4. Bring up the same Compose project. Verify that your catalog is intact and previously saved magazines, comics and snapshots still open before retiring the old media storage.

A new mount does not automatically copy or erase files in the old volume. Never use `docker compose down -v` to switch folders.

## Build from source on localhost

From a Git checkout, run:

~~~sh
docker compose -f compose.build.yaml up -d --build
~~~

This alternative listens on localhost and uses the same named volumes as the root Compose. Open `http://localhost:8080`. A fresh local build without a custom first-run password uses `admin` / `admin` on localhost and asks you to replace it.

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

## Switching an existing source build to the prebuilt image

Keep the existing Compose project name and all three volume mappings. The new root file uses the same default volume names and preserves the existing account. Stop the old container after scans and transfers finish, then start the new root Compose in the same project. If you rely on localhost-only access, keep your previous port mapping or use `compose.build.yaml` instead. If an old installation still uses the unchanged legacy password, finish setup locally before switching to the registry image.

## Moving an existing install to a Git checkout

Clone into a separate directory first. Check the mounts at `/data`, `/magazines`, and `/comics`, and keep its port and trusted-host settings. If changing Compose project names, explicitly reference the old volume names in an untracked Compose override. Back up all three locations, wait for scans and downloads to finish, and stop the old container before starting the replacement against its volumes. Never run both copies against the same live data.
