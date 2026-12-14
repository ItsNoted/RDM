# Reading Discovery Manager

**Find what to read next. Keep what you download.**

Reading Discovery Manager (RDM) is a self-hosted catalog and PDF library. It starts with magazines, but the app is designed around reading material rather than one publication format. A fresh install includes source presets, not a copy of anyone’s library.

| Page | What it does |
| --- | --- |
| **Discover** | Browse publications in a grid or list. Recently added titles appear first by default. You can also sort by the latest known issue year. |
| **Public Domain** | Explore eligible archive issues by title or decade. |
| **Indexer** | Search the local catalog and text extracted from saved PDFs. Remote search checks public-domain title metadata and shows results as each Internet Archive collection responds. |
| **My Library** | Read saved PDFs in your browser and find them on disk by publication and year. |

## Get started

With Git and Docker Compose installed:

~~~sh
git clone https://github.com/ItsNoted/Reader-Discovery-Manager.git
cd Reader-Discovery-Manager
docker compose up -d --build
~~~

### First run

1. Open [http://localhost:8080](http://localhost:8080) and sign in with username `admin` and password `admin`. Choose a new password when prompted.
2. Go to **Admin → Sources** and click **Scan all**. This checks your enabled sources for issues without downloading any PDFs.
3. Return to **Discover** to see titles as the scan finds them. Open a title to browse its issues.

You don’t have to wait for every source to finish. Automatic PDF downloads are off by default. In **Settings → Downloads**, you can choose one, two, or three simultaneous downloads. The default is one.

**Keep RDM private.** The login protects the library and settings. Compose listens on localhost by default, and the default password only works at a loopback address. For a LAN or remote installation, [set a strong first-run password before opening access](docs/configuration.md#sign-in-and-passwords), and use HTTPS or a private tunnel. Add only sources you trust.

## Sources

RDM starts with **24 sources**. The bundled **Source Catalog** lists **200 sources** in total. Go to **Admin → Sources → Browse source catalog**. The catalog opens in **Grid** view; switch to **List** for a more compact view. The newest catalog additions appear first, and the **New** filter shows the latest batch. Either year sort uses the latest known issue year and leaves undated entries last. Search or filter by category, then choose **Add** next to a source you want. Each entry includes a description and the last checked issue count. RDM checks the official catalog for additional optional sources about daily. Use **Check for updates** to check sooner. Newly listed sources show in **New**, with no reinstall or rebuild required. Nothing is added or scanned until you choose **Add**. **Add all new** adds only the unconfigured sources in the newest batch. Eligible sources then scan one at a time without starting PDF downloads. Your existing sources are not changed. If the update host is unreachable or the feed is invalid, the last saved catalog stays available, or the bundled catalog if no update has been downloaded.

### Add a source by URL

1. Go to **Admin → Sources → Add source**.
2. Enter the publication name, select its category, and paste the URL of the page that lists issues. For example, the publisher’s magazine archive is the source URL, not its home page.
3. Pick the source type: **Publisher archive** for a page with issue PDF links, **Publisher issue pages** if the archive links to separate issue pages, or **RSS** for a feed. For a single, authorized PDF, use **Direct PDF** and paste the direct file URL.
4. Save. RDM queues an initial scan for new archives and feeds. A **Direct PDF** is added as a listing without a scan, and catalog-only websites still require a manual scan. Check progress in **Sources**. The initial scan catalogs issues without downloading PDFs.

Use an official or authorized archive. A URL can open in a browser without offering a downloadable issue; RDM does not bypass sign-ins or paywalls. See [Contributing](CONTRIBUTING.md) if you want to share a source with other installs.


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

## Storage and upgrades

| Volume | Contents |
| --- | --- |
| `data` → `/data` | SQLite catalog, settings, download history, search index, and generated covers |
| `magazines` → `/magazines` | Downloaded PDF files, usually grouped by publication and year |

### Choose where PDFs go

To save PDFs in a folder you can open directly, set `RDM_MAGAZINES_DIR` to an absolute path on the Docker host. It can be on a local disk or a NAS that is already mounted on that host.

~~~sh
export RDM_MAGAZINES_DIR="/mnt/library/Magazines"
mkdir -p "$RDM_MAGAZINES_DIR"
docker compose -f compose.yaml -f compose.storage.yaml up -d --build
~~~

The folder needs to be writable by the container user (UID and GID `1000:1000` on Linux). Without the storage override, the default named volume remains in use. The database always stays separate. See [moving an existing library](docs/configuration.md#moving-existing-pdfs-to-a-host-folder) before switching storage.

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

Back up both volumes. When upgrading an existing install, retain its actual volumes and local Compose overrides. Let active scans and downloads finish before recreating the container. Do not use `docker compose down -v` for an upgrade.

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
