# Security status

**Checked:** 2026-12-26 (Eastern)

**Revision reviewed:** `main@84332027d8aa998bf1ce29ce8458bf94750518c4`

Gitleaks 8.30.1 scanned 303 commits and found the same three previously reviewed historical candidates. Semgrep 1.189.0 (security-audit and secrets rules) scanned 118 files, three unchanged signals, zero diagnostics. Trivy 0.77.0 used the fresh December 26 database: nine pinned Python dependencies, release image `sha-2283fb1c72109dd72ea6ddc7acdf89b47cb38cc2` (48 Python, 90 Debian packages); reviewed source differs only in catalog assets. Debian reports 270 entries without listed fixes; nine existing SQLite advisories were reclassified from unknown to medium, no new affected package/CVE pairs. Pillow 13.0.0 CVE-2026-137940 still has no released fix; no direct ImageMath use found. No new actionable application patch; private GitHub security alerts unavailable.

No running instance was changed or deployed.
