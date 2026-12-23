# Reading Discovery Manager

<a href="https://fossfeed.com/p/1032"><img src="https://fossfeed.com/embed/1032/badge-firelight.svg?style=plastic" alt="FOSSFEED Featured Project" /></a>

**Find what to read next. Keep what you download.**

Reading Discovery Manager (RDM) is a self-hosted discovery, download, and library manager for magazines, comics, ebooks, and saved web pages. Find material across supported archives, download it to your own storage, and keep track of what you have and what is missing. A fresh installation includes source presets, not anyone’s library.

[Browse the catalog](https://itsnoted.github.io/RDM/) | [Noted walkthrough](https://fossfeed.com/noted/rdm-magazine-comic-discovery) | [Submit a source](CONTRIBUTING.md)

### Screenshots

| Discover | Insights | Downloads |
| :---: | :---: | :---: |
| [![Browse magazine covers](docs/images/rdm-gallery-discover.png)](docs/images/rdm-gallery-discover.png) | [![Library statistics and storage](docs/images/rdm-gallery-insights.png)](docs/images/rdm-gallery-insights.png) | [![Live download queue](docs/images/rdm-gallery-downloads.png)](docs/images/rdm-gallery-downloads.png) |
| Browse magazines by title and category. | Track collection progress and storage. | Follow downloads in real time. |

*Click any screenshot to view it at full size.*

> [!NOTE]
> **RDM is built for discovery and organizing reading material.** It provides basic in-browser readers for saved PDFs, EPUBs, and optional web snapshots.
>
> **For reading:** [Okular](https://okular.kde.org/) is a free, open-source desktop PDF reader for Windows and Linux. [Komga](https://komga.org/) is a self-hosted web app for reading PDFs in your browser.

## Main features

- **Magazine and comic discovery:** Browse an expanding [public source catalog](https://itsnoted.github.io/RDM/), search by title or category, explore publication runs, and download individual issues or whole available collections.
- **Over two million searchable free-book catalog entries:** Discover public-domain and open-access books from [Project Gutenberg](https://www.gutenberg.org/), [Wikisource](https://en.wikisource.org/), and [Open Library](https://openlibrary.org/). Search by title or author, download available unrestricted EPUBs with live byte and percentage progress, and read them in the built-in full-screen reader. Catalog totals change and may include overlapping works and editions; not every record has an EPUB.
- **Web snapshots:** Capture supported public web pages into a single searchable, read-only HTML file, follow capture progress, and open the saved page in a full-screen viewer. Optional isolated browser worker.
- **OPDS 1.2:** Let compatible reading apps browse and download saved books, magazines, and comics using dedicated, revocable catalog credentials.
- **My Library:** Grid and list views, title covers, missing-issue counts, direct links to missing issues, individual or bulk downloads, and PDF attachment for a missing catalog issue.
- **Downloads:** Live byte-level progress, transfer speed, simultaneous download limits, pause/resume, retries, history, and optional automatic clearing of completed transfers.
- **Sources and catalog:** Add a single source or add all catalog sources with an inline confirmation; queue initial scans, filter source errors, and pick up newly published catalog entries without rebuilding the application.
- **Files and organization:** Browse saved files, search filenames and folders, organize PDFs by publication and year, and remove unwanted saved copies.
- **Indexer and Insights:** Search the local catalog and indexed PDF text; see collection totals, coverage, and download history.
- **Private by default:** Password-protected administration, optional device push notifications for new catalog sources, and persistent local data. No paid AI service required.

## Workspace

| Page | What it does |
| --- | --- |
| **Discover** | Browse magazines, comics, and books; search and filter titles. |
| **My Library** | Browse downloaded publications, open readers, and find missing issues from your enabled catalog sources. |
| **Catalog / My Sources** | Discover available sources, enable or scan them, and review errors. |
| **What's New** | See newly available issues from your sources. |
| **Downloads** | Manage the queue and watch live transfer progress. |
| **Files** | Browse saved files, folders, books, comics, and optional web snapshots. |
| **Indexer / Insights** | Search indexed content and review collection statistics. |
| **Settings** | Manage account access, download limits, automatic downloads, push notifications, and OPDS. |

## Books and web snapshots

**Discover → Books** searches three free ebook providers:

- **[Project Gutenberg](https://www.gutenberg.org/):** RDM indexes the official weekly CSV locally and saves verified U.S. public-domain EPUBs from Gutenberg's published generated-content mirror. The index refreshes on visits after seven days.
- **[Wikisource](https://en.wikisource.org/wiki/Help:OPDS):** RDM indexes the English export-ready OPDS catalog and downloads EPUBs from the official WS Export service. The catalog is refreshed on visits after one day. The export-ready catalog is a curated subset of Wikisource, not its entire collection of texts.
- **[Open Library](https://openlibrary.org/):** Live on-demand search using the public search API. RDM selects public-access editions only, checks Internet Archive's item metadata and unrestricted EPUB file availability when saving, marks unavailable editions to prevent repeated failed requests, and excludes borrow-only or access-restricted books. Searches are cached and rate limited; no bulk harvesting or account required.

All three providers are selected by default. The combined catalog total is shown separately from the filtered result count, and individual providers can be selected. Saved EPUBs appear together in **My Library → Books** and **Files → Books**. Read within RDM or download the original EPUB; no external account or API key is needed. Books default to /data/books, grouped by author. Set RDM_BOOKS_ROOT to a separate writable mounted directory if preferred. Source license and attribution still apply; check local copyright law.

**Files → Web Snapshots** optionally saves public HTTPS pages as searchable, read-only HTML. Interactive media and sites that deny automated access may not capture. Each snapshot is stored in /data/web-snapshots. The browser runs in a separate network-isolated sidecar, not inside RDM. Clone the repository, then enable it with:

    docker compose -f compose.yaml -f compose.snapshots.yaml up -d

The override uses the files in snapshot-worker/. Match RDM_SNAPSHOT_UID and RDM_SNAPSHOT_GID to the RDM container user if different from 1000. Docker Engine must support isolated bridge gateway mode. Choose a non-overlapping subnet if 172.30.251.0/24 conflicts, updating both the worker proxy and relay IP accordingly. The capture limit is 16 MiB per page and 1 GiB in storage. Books work without this optional sidecar.

## OPDS reading apps

In Settings → OPDS, enable the optional read-only catalog, copy its URL, and save the generated password (shown once). Use the username `rdm` and this password in a compatible OPDS 1.2 client. Only saved books (EPUB), magazines (PDF), and comics (PDF or CBZ) are exposed. Disabling OPDS or generating a new password revokes the previous credential; the regular RDM login is not exposed. Use HTTPS when accessing the catalog outside a trusted local network.

## Quick install

On Linux x86-64, save this as `compose.yaml`. Edit the host paths on the left of each volume mapping if needed.

```yaml
services:
  rdm:
    image: ghcr.io/itsnoted/rdm:latest
    restart: unless-stopped
    ports:
      - "8080:8080"
    environment:
      RDM_GENERATE_INITIAL_PASSWORD: "1"
    volumes:
      - ./data:/data
      - ./magazines:/magazines
      - ./comics:/comics
      - ./snapshots:/data/web-snapshots
```

For a fresh installation, create the directories and grant RDM's default container user write access, then start it:

```sh
mkdir -p data magazines comics snapshots
sudo chown 1000:1000 data magazines comics snapshots
docker compose up -d
```

### First login

RDM generates a unique temporary password on the first startup. On the Docker host, open a terminal in the same directory as your `compose.yaml` and run:

```sh
docker compose exec rdm cat /data/first-run-password
```

Copy the password printed in the terminal, then open `http://<server-ip>:8080` and sign in with:

- **Username:** `admin`
- **Password:** the generated password from the command above

RDM prompts you to choose a new password before opening the library. The temporary password file is then removed. If the file does not exist on an existing installation, use your current RDM password; recreating the container does not reset the account.

If port 8080 is taken, change the mapping to `"8090:8080"` and open `http://<server-ip>:8090`. The example above keeps data, magazines, comics and snapshots in separate host folders. Snapshot capture requires the optional worker described earlier. Existing installations should retain their current mounts and copy any existing snapshots before adding a separate snapshots mount.

Keep RDM on a trusted network. The Compose file publishes its port on all interfaces; don’t forward plain HTTP to the Internet.

A fresh install shows five magazine issues and five comic series in Discover, with bundled covers. These are listings, not downloaded files. Choose **Scan starter sources** to find more issues, or browse the **Catalog** to add sources. You can dismiss the **Start here** panel and scan later in **My Sources**. Automatic downloads are off by default.

[Build from source on localhost](docs/configuration.md#build-from-source-on-localhost)

## Sources

RDM ships with starter sources and a larger optional [public catalog](https://itsnoted.github.io/RDM/). Go to **Catalog** to browse available sources in grid or list view; covers, descriptions, issue counts, categories, and public-domain indicators are included when available. Newly published sources can appear without a container rebuild.

Use **Add** for one source or **Add all** to add unconfigured catalog sources after confirming. Initial scans are queued rather than starting all at once. Adding a source catalogs its available issues; it does not automatically download them. Open **My Sources** to scan a source, scan all, or filter errors. Discovery and the missing list reconcile issues indexed by enabled catalog sources. If the official feed is unavailable, the last successfully saved catalog remains available.

The public catalog and app consume shared source metadata, so only titles with working source entries belong in the catalog. Catalog totals change as sources are added or updated; see the live catalog for current counts.

### Add a source by URL

1. Go to **Admin → Sources → Add source**.
2. Enter the publication name, select its category, and paste the URL of the page that lists issues. For example, the publisher’s magazine archive is the source URL, not its home page.
3. Pick the source type: **Publisher archive** for a page with issue PDF links, **Publisher issue pages** if the archive links to separate issue pages, or **RSS** for a feed. For a single, authorized PDF, use **Direct PDF** and paste the direct file URL.
4. Save. RDM queues an initial scan for new archives and feeds. A **Direct PDF** is added as a listing without a scan, and catalog-only websites still require a manual scan. Check progress in **Sources**. The initial scan catalogs issues without downloading PDFs.

Use an official or authorized archive. A URL can open in a browser without offering a downloadable issue; RDM does not bypass sign-ins or paywalls. See [Contributing](CONTRIBUTING.md) if you want to share a source with other installs.


All 24 starter magazine covers are bundled with the app and display before the first scan, even offline. [Cover credits](docs/magazine-cover-credits.md).

### Cover and metadata credits

**OpenMagDB (Open Magazine DB)** provides selected magazine title covers and publication metadata for the RDM catalog preview. It is a metadata catalog, not a source for issue downloads.

### Publish optional catalog updates

The starter sources and existing catalog are bundled. Future optional additions that work with the built-in direct publisher scanner can be published by updating `app/source_catalog_feed.json` on the public `catalog-feed` branch of this repository. The app reads only that fixed address:

```text
https://raw.githubusercontent.com/ItsNoted/Reader-Discovery-Manager/catalog-feed/app/source_catalog_feed.json
```

To bootstrap the feed, create the branch from the release that contains the empty revision-zero file. Keep the branch public. Publish cumulative snapshots, increase `revision` for each change, and assign one new UTC timestamp to all entries in a batch. Don’t reuse an old revision number or move the branch backward. Test at least five distinct, complete publisher-authorized issues for each new listing. Only include listings whose official archive links those PDFs directly, on the same HTTPS host, with a recognizable whole-issue label such as **Download full issue**, **Issue 12**, or **May 2025**.

```json
{
  "schema_version": 1,
  "revision": 1,
  "entries": [
    {
      "name": "Example Magazine",
      "url": "https://publisher.example.com/issues/",
      "category": "Computing & Gaming",
      "description": "The publisher’s archive of complete monthly issues.",
      "scanner": "direct-publisher-pdf-v1",
      "issue_count": 42,
      "checked_on": "2026-12-14",
      "latest_issue_year": 2026,
      "catalog_batch": "2026-12-14T18:00:00Z"
    }
  ]
}
```

The feed contains metadata only. Don’t include scanner code, custom rules, credentials, query strings, preview files, or cover URLs. An archive requiring another scanner or a redirect must be supported in a new release first. Updating the feed alone does not require a rebuild. The last successful snapshot is saved with your app data. Set `RDM_CATALOG_AUTO_CHECK=0` to turn off scheduled checks while keeping the manual button.

### Publishing a curated issue index

Publish the cumulative v2 snapshot to `app/source_catalog_feed_v2.json` on the same public `catalog-feed` branch. Keep `app/source_catalog_feed.json` readable for older installs; the two feeds have separate revisions and last-good caches. Only the filename and top-level `schema_version: 2` change for existing direct entries. New curated entries use `scanner: "publisher-issue-index-v1"` and add:

```json
{
  "pdf_hosts": ["official-cdn.example.com"],
  "issues": [
    {"title": "Issue 48", "date": "2025-08", "url": "https://official-cdn.example.com/issues/issue-48.pdf"}
  ]
}
```

This short example shows the shape, not a publishable entry. An entry needs 5–500 distinct complete, publisher-authorized issues, an exact `issue_count`, and a `latest_issue_year` matching the list. Use dates from 2000 onward; accepted precision is `YYYY`, `YYYY-MM`, or `YYYY-MM-DD`. List only public HTTPS PDF URLs that work without redirects, sign-in, credentials, queries, or tokens. A publisher-approved CDN needs its exact host in `pdf_hosts` (at most eight); the archive hostname is allowed by default. The full v2 snapshot is limited to 2 MiB and 10,000 indexed PDFs. No code, selectors, or cover downloads are permitted. The verified Railway Modeller Australia archive alone accepts the explicitly allowlisted, normal public Google Drive download URL in the fixed form `https://drive.usercontent.google.com/download?id=ID&export=download`; all other curated sources still reject query strings. Verify URLs before publishing and increment the v2 revision. For an existing source, leave its original batch stamp intact when extending its issue list.

New listings appear under **New**. Checking for updates or browsing the catalog does not contact publishers, add sources, or download PDFs. **Add** indexes the listed metadata locally; the usual **Scan** and scheduled scans reconcile opted-in, enabled sources from the latest saved list. A curated index does not discover new issues from the publisher automatically. Automatic PDF downloads are not offered for curated sources; use the usual explicit download button. A withdrawn link may no longer be downloaded; existing downloaded files and history are preserved. Turn a source off from **Sources** to pause its scheduled reconciliation. Once a release supports v2, publishing a newer snapshot does not require a rebuild.

## Catalog push notifications

Optional device notifications are off by default. Open RDM over HTTPS, then select
**Settings → Catalog notifications → Enable on this device** and accept the browser prompt.
On iPhone or iPad, use Safari to add RDM to your Home Screen, then open that installed copy.
Repeat on each device you want notified, or turn it off in that device’s Settings.
The in-app bell works independently.

RDM stores subscriptions and its private push key only in its persistent data volume.
The chosen browser push provider receives the encrypted count for each batch of new sources,
not the titles, reading history or downloads. To use push behind a reverse proxy, configure
the proxy and trusted forwarding so RDM sees HTTPS. Do not make your RDM instance public just
to enable push; a trusted HTTPS connection on your private network is enough.

## Storage and upgrades

| Volume | Contents |
| --- | --- |
| `data` → `/data` | SQLite catalog, settings, download history, search index, and generated covers |
| `magazines` → `/magazines` | Downloaded PDF files, usually grouped by publication and year |
| `comics` → `/comics` | Downloaded comic PDFs and CBZs, grouped by series |
| `/data/books` (or `RDM_BOOKS_ROOT`) | Downloaded EPUBs, grouped by author |
| Optional separate host mount → `/data/web-snapshots` | Saved HTML snapshots and their index (when enabled) |

In **Settings → Downloads**, select one to three simultaneous downloads, set the maximum magazine PDF size (1–16384 MiB, 2048 MiB by default), configure automatic downloads, and enable **Auto-clear completed download history** if desired. Automatic clearing is off by default. Turning it on hides existing and future completed entries without deleting saved PDFs or affecting other jobs.

### How downloads are saved

Whether you use a host folder or a Docker volume, RDM groups PDFs by publication and year. Here is an example:

```text
/magazines/
└── Example Magazine/
    ├── 2025/
    │   └── Example Magazine - 2025-12 - Issue 042.pdf
    ├── 2026/
    │   ├── Example Magazine - 2026-01 - Issue 043.pdf
    │   └── Example Magazine - Spring 2026.pdf
    └── Unknown year/
        └── Example Magazine - Issue 001.pdf
```

Seasonal and combined issue labels are kept when available. If RDM cannot determine a year, it uses `Unknown year` rather than guessing. The catalog and cover cache stay in the separate `/data` volume.

Configure media locations using the Compose volume mappings (not the Settings page); see [host folder configuration](docs/configuration.md#use-host-folders). Back up the data, magazines, comics, snapshots, and any separately mounted book storage. When upgrading an existing install, retain its actual volumes, Compose project name, and local overrides. The main Compose now publishes on all interfaces; use the source-build file or keep your previous port mapping if you want loopback only. Let active scans and downloads finish before recreating the container. Do not use `docker compose down -v` for an upgrade.

## Project layout

~~~text
app/                  Python application, source adapters, and preset metadata
  static/             Browser UI: HTML, CSS, and JavaScript
tests/                Offline fixtures and regression tests
docs/                 Configuration and migration notes
.github/              Pull request template
~~~

- [Configuration and test commands](docs/configuration.md)
- [How to contribute a source](CONTRIBUTING.md)

## License

The original RDM source is available under the [MIT License](LICENSE). Third-party dependencies, including [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright), retain their own license terms. The project license does not cover publications, PDFs, or cover images.

### Import and organize local PDFs

In **My Library → Import ZIP**, choose a ZIP and an existing magazine or enter a title. Review the suggested issue numbers and dates, optionally add a magazine description, then select the PDFs to save. Upload and import progress are shown separately. RDM checks filenames first and uses readable first-page text to fill missing details. Image-only covers or uncertain matches may need manual review. The ZIP is never extracted using its internal paths.

The default upload limit is **10 GB** (10,000,000,000 bytes). Set `RDM_ZIP_MAX_BYTES` on the container to raise or lower it. Allow room for the archive, unpacked PDFs, and the saved library files. For large imports, mount a writable scratch directory (for example, `./import-work:/import-work`) and set `TMPDIR=/import-work`. RDM preserves at least 4 GiB of free space on the volumes it uses. A reverse proxy may need higher upload and request time limits too.

Open a magazine in **My Library** to **Add missing issue** by PDF upload or direct URL, or use **Organize Files** to review suggested filenames and year folders before applying them. The organizer never overwrites a destination or automatically selects possible duplicates. In **Files**, **Delete PDF** permanently removes the saved copy after you acknowledge it; the issue listing stays.

## Comics

RDM ships with starter comic sources and additional verified comic collections available in **Catalog → Comics**. Each optional entry shows its cover, description, and issue count. **Add** puts the run in **Discover → Comics** immediately without downloading files. The catalog includes metadata and cover thumbnails, not full comic files. Verified refers to the publisher and issue links, not public-domain status.

The Comics catalog lists newly added sources first and checks the project's official data feed when you browse it, at most once every two hours. After installing a version that supports this feed, new catalog entries appear without pulling or rebuilding the app. The bundled and last successfully checked catalogs remain available offline. Set `RDM_CATALOG_AUTO_CHECK=0` to disable automatic catalog checks.

To submit an optional comic source, open a pull request for `app/comic-catalog.json`. Use a new stable catalog ID, the full run with at least three verified direct issue PDFs, and a small source cover at `app/static/comic-catalog-covers/<slug>.webp`. Keep the existing IDs, issue numbers, and storage names unchanged. Do not submit full comic files.

Download an issue when you want it. RDM saves PDF and CBZ comics (publisher CBR downloads are converted to CBZ) in the separate persistent volume at `/comics`. **My Library → Comics** groups your saved issues by series in Grid and List views. You can also view the files under **Files → Comics**, follow transfers in **Downloads**, and compare saved and cataloged issues in **Insights**.

### Reviewed comic download notices

The daily comic link check is advisory and cannot publish notices or remove sources. After manually confirming an unresolved download problem, maintainers can update `app/comic-download-notices.json`. Entries are keyed by the existing comic source slug. Use `{"issues":[2]}` for a specific issue number, or `{"source":true}` only for a verified source-wide problem. Remove the entry or affected issue number after confirming a repair. The comic catalog refresh picks up this list along with its normal two-hour GitHub check. Notices never hide a listing, block a retry, or affect saved comics.
