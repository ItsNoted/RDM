# Security status

**Checked:** 2026-12-23 (Eastern)

**Revision reviewed:** `main@082e104c80d2ecdfe891562f2f293015383e2d86`

Gitleaks reported three previously reviewed historical fingerprints, unchanged. Semgrep covered 116 files with 33 previously seen signals and zero parser diagnostics; new queue changes were reviewed. Trivy scanned nine pinned Python dependencies at main and the available pinned runtime fc836736b7d58225fd62a630e68772d243e90923 (48 Python and 90 Debian packages); newer exact images were unavailable. Pillow 13.0.0 has a new medium-severity advisory CVE-2026-137940, no fixed package published, no direct use of the affected API found. Debian reported 249 entries without listed fixed versions. No new application patch was confirmed.

No running instance was changed or deployed.
