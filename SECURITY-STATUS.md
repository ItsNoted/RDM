# Security status

**Checked:** 2026-12-19 (Eastern)

**Revision reviewed:** `main@dba3cc766eb35f5a1546232eb9342ad867a98f2b`

Gitleaks scanned 252 reachable commits; the three rule matches were historical shared URLs or a SQL string, not confirmed embedded credentials. Semgrep checked 100 files and flagged patterns for review. Trivy checked the pinned direct requirements and the exact published image. The image had six pip advisories.

[PR #187](https://github.com/ItsNoted/RDM/pull/187) merged as `90f859907d59400e62fd155d159e2ed861de41c8`. The build now uses a patched installer and removes it before shipping. All 191 isolated regression tests passed, and the candidate image had no Python advisories across 48 packages. The Debian scan reported 236 upstream advisory entries with no listed fixed version. No running instance was changed.
