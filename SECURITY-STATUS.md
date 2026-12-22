# Security status

**Checked:** 2026-12-22 (Eastern)

**Revision reviewed:** `main@610e97cc01493970a571e2cc29af50f73c5378d6`

The redacted Gitleaks review returned the same three previously reviewed history matches and no new candidates. Semgrep covered 116 files and returned 33 review signals with no parser diagnostics; the newer SQL construction, escaped markup and whitelist assignments were reviewed. No new application patch was confirmed. Trivy found no advisories in nine pinned direct Python dependencies or 48 Python packages in the published image for this exact revision. Its Debian base had 246 advisory entries with no fixed version listed by the refreshed database.

No running instance was changed or deployed.
