# Security status

**Checked:** 2026-12-25 (Eastern)

**Revision reviewed:** `main@84332027d8aa998bf1ce29ce8458bf94750518c4`

Gitleaks 8.30.1 scanned 312 reachable Git commits and found the same three previously reviewed historical candidates. Semgrep 1.189.0 (security-audit and secrets rules) scanned 118 files, yielding three reviewed signals and zero parser diagnostics. Trivy 0.77.0 (fresh December 25 database) scanned nine pinned Python dependencies and release image `sha-2283fb1c72109dd72ea6ddc7acdf89b47cb38cc2` (48 Python and 90 Debian packages); the current revision changes only public catalog cover assets relative to that image. Debian reported 270 entries without listed fixes; the package index offers no upgrades. Pillow 13.0.0's CVE-2026-137940 still awaits a released 13.1.0 and the affected API is not used directly. Isolated regression checks: 35 of 36 passed; the remaining archival-date expectation conflicts with the existing date-range policy. No new actionable security patch confirmed. GitHub private security alerts were unavailable.

No running instance was changed or deployed.
