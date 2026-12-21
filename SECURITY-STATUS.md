# Security status

**Checked:** 2026-12-21 (Eastern)

**Revision reviewed:** `main@ed2602cf0abcdb792b64ebd8bed3f7cb84a37543`

The redacted Gitleaks review returned the same three previously reviewed history matches and no new candidates. Semgrep covered 108 files and returned 18 matches, with no new rule and file combinations compared with the previous review. Trivy found no advisories in nine pinned direct Python dependencies or 48 Python packages in the published image for this exact revision. Its Debian base had 245 advisory entries with no fixed version listed by the refreshed database.

No application patch was confirmed. No running instance was changed or deployed.
