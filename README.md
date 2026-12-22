# Reading Discovery Manager

<a href="https://fossfeed.com/p/1032"><img src="https://fossfeed.com/embed/1032/badge-firelight.svg?style=plastic" alt="FOSSFEED Featured Project" /></a>

**Find what to read next. Keep what you download.**

Reading Discovery Manager (RDM) is a self-hosted catalog and PDF library. It starts with magazines, but the app is designed around reading material rather than one publication format. A fresh install includes source presets, not a copy of anyone’s library.

[Browse the catalog](https://itsnoted.github.io/RDM/) | [Noted walkthrough](https://fossfeed.com/noted/rdm-magazine-comic-discovery) | [Submit a source](CONTRIBUTING.md)

![Magazine covers in RDM’s Discover grid](docs/images/rdm-discover-grid.png)

> [!NOTE]
> **RDM is built for discovery and organizing reading material.** It provides basic in-browser readers for saved PDFs, EPUBs, and optional web snapshots.
>
> **For reading:** [Okular](https://okular.kde.org/) is a free, open-source desktop PDF reader for Windows and Linux. [Komga](https://komga.org/) is a self-hosted web app for reading PDFs in your browser.

| Page | What it does |
| --- | --- |
| **Discover** | Browse publications in a grid or list. Recently added titles appear first by default. You can also sort by the latest known issue year. |
| **Public Domain** | Explore eligible archive issues by title or decade. |
| **Indexer** | Search the local catalog and text extracted from saved PDFs. Remote search checks public-domain title metadata and shows results as each Internet Archive collection responds. |
| **My Library** | Read saved PDFs in your browser and find them on disk by publication and year. |

## Books and web snapshots

**Discovery → Books** indexes the official Project Gutenberg weekly CSV locally, searches title and author, and saves verified U.S. public-domain EPUBs from its published generated-content mirror. Books can be read in the browser or downloaded. Files default to /data/books; set RDM_BOOKS_ROOT to a separate writable mounted directory for another location. The catalog refreshes on visits after seven days. Check local copyright law outside the U.S.

**Files → Web Snapshots** optionally saves public HTTPS pages as searchable, read-only HTML. Interactive media and sites that deny automated access may not capture. Each snapshot is stored in /data/web-snapshots. The browser runs in a separate network-isolated sidecar, not inside RDM. Clone the repository, then enable it with:

    docker compose -f compose.yaml -f compose.snapshots.yaml up -d

The override uses the files in snapshot-worker/. Match RDM_SNAPSHOT_UID and RDM_SNAPSHOT_GID to the RDM container user if different from 1000. Docker Engine must support isolated bridge gateway mode. Choose a non-overlapping subnet if 172.30.251.0/24 conflicts, updating both the worker proxy and relay IP accordingly. The capture limit is 16 MiB per page and 1 GiB in storage. Books work without this optional sidecar.

## OPDS reading apps

In Settings → OPDS, enable the optional read-only catalog, copy its URL, and save the generated password (shown once). Use the username `rdm` and this password in a compatible OPDS 1.2 client. Only saved books (EPUB), magazines (PDF), and comics (PDF or CBZ) are exposed. Disabling OPDS or generating a new password revokes the previous credential; the regular RDM login is not exposed. Use HTTPS when accessing the catalog outside a trusted local network.

## Quick install

On Linux x86-64, save the [Compose file](compose.yaml) as `compose.yaml` and run:

~~~sh
docker compose up -d
~~~

Open `http://<server-ip>:8080` and sign in as `admin`. On the Docker host, get the first-run password:

~~~sh
docker compose exec rdm cat /data/first-run-password
~~~

RDM asks you to replace it before opening the library and removes the file afterward. On an existing install, keep using your current password.

If port 8080 is taken, change the mapping to `"8090:8080"` and open `http://<server-ip>:8090`. The main Compose keeps data, magazines, and comics in named Docker volumes. For a fresh install with editable host paths, use the [host-folder example](examples/compose.yaml) instead.

Keep RDM on a trusted network. The Compose file publishes its port on all interfaces; don’t forward plain HTTP to the Internet.

A fresh install shows five magazine issues and five comic series in Discover, with bundled covers. These are listings, not downloaded files. Choose **Scan starter sources** to find more issues, or browse the **Catalog** to add sources. You can dismiss the **Start here** panel and scan later in **My Sources**. Automatic downloads are off by default.

[Build from source on localhost](docs/configuration.md#build-from-source-on-localhost)

## Sources

RDM starts with **24 verified sources**: publisher or organization archives checked for working issue downloads. Broad Internet Archive collections and the Modernist Journals Project remain available in the Source Catalog, but aren’t enabled by default. This change does not replace any sources on existing installs. The bundled **Source Catalog** lists **200 sources** in total. Go to **Admin → Sources → Browse source catalog**. The catalog opens in **Grid** view; switch to **List** for a more compact view. The newest catalog additions appear first, and the **New** filter shows the latest batch. Either year sort uses the latest known issue year and leaves undated entries last. Search or filter by category, then choose **Add** next to a source you want. Each entry includes a description and the last checked issue count. RDM checks the official catalog for additional optional sources about daily. Use **Check for updates** to check sooner. Newly listed sources show in **New**, with no reinstall or rebuild required. Nothing is added or scanned until you choose **Add**. **Add all new** adds only the unconfigured sources in the newest batch. Eligible sources then scan one at a time without starting PDF downloads. Your existing sources are not changed. If the update host is unreachable or the feed is invalid, the last saved catalog stays available, or the bundled catalog if no update has been downloaded.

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

In **Settings → Downloads**, you can enable **Auto-clear completed download history**. It is off by default. Turning it on hides existing and future completed entries without deleting saved PDFs or affecting other jobs.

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

Back up the data, magazines, and comics volumes. When upgrading an existing install, retain its actual volumes, Compose project name, and local overrides. The main Compose now publishes on all interfaces; use the source-build file or keep your previous port mapping if you want loopback only. Let active scans and downloads finish before recreating the container. Do not use `docker compose down -v` for an upgrade.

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

RDM ships with **12 starter comic sources** and **20 additional free, verified comic collections** to add from **Catalog → Comics**. Each optional entry shows its cover, description, and issue count. **Add** puts the run in **Discover → Comics** immediately without downloading files. The catalog includes metadata and cover thumbnails, not full comic files. Verified refers to the publisher and issue links, not public-domain status.

The Comics catalog lists newly added sources first and checks the project's official data feed when you browse it, at most once every two hours. After installing a version that supports this feed, new catalog entries appear without pulling or rebuilding the app. The bundled and last successfully checked catalogs remain available offline. Set `RDM_CATALOG_AUTO_CHECK=0` to disable automatic catalog checks.

To submit an optional comic source, open a pull request for `app/comic-catalog.json`. Use a new stable catalog ID, the full run with at least three verified direct issue PDFs, and a small source cover at `app/static/comic-catalog-covers/<slug>.webp`. Keep the existing IDs, issue numbers, and storage names unchanged. Do not submit full comic files.

Download an issue when you want it. RDM saves PDF and CBZ comics (publisher CBR downloads are converted to CBZ) in the separate persistent volume at `/comics`. **My Library → Comics** groups your saved issues by series in Grid and List views. You can also view the files under **Files → Comics**, follow transfers in **Downloads**, and compare saved and cataloged issues in **Insights**.

### Reviewed comic download notices

The daily comic link check is advisory and cannot publish notices or remove sources. After manually confirming an unresolved download problem, maintainers can update `app/comic-download-notices.json`. Entries are keyed by the existing comic source slug. Use `{"issues":[2]}` for a specific issue number, or `{"source":true}` only for a verified source-wide problem. Remove the entry or affected issue number after confirming a repair. The comic catalog refresh picks up this list along with its normal two-hour GitHub check. Notices never hide a listing, block a retry, or affect saved comics.
