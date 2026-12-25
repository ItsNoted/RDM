# Security status

**Checked:** 2026-12-24 (Eastern)

**Revision reviewed:** `main@30d838bb57946b6dbe7262154a8d56b464f3aff6`

Gitleaks 8.30.1 found three previously reviewed historical candidates, unchanged. Semgrep 1.190.0 scanned 117 files, 33 existing signals, zero parser diagnostics. Trivy 0.77.0 (fresh December 24 database) scanned nine pinned Python dependencies and the published release image at `55d60500fc0fffe9299cd9a8e4598e279cd2b2ec` (48 Python and 90 Debian packages); the current README-only revision has no image tag. Debian reported 251 entries without listed fixes. Pillow 13.0.0 still has CVE-2026-137940; upstream identifies 13.1.0 as fixed, but PyPI does not yet offer it and source review found no direct use of the affected API. No new actionable application fix was confirmed.

No running instance was changed or deployed.
