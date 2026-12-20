# Security status

**Checked:** 2026-12-20 (Eastern)

**Revision reviewed:** `main@f9d4554be19729a9880c1f2d8470b5e59fb98b2f`

Gitleaks scanned 331 reachable commits and found the same three historical pattern matches previously reviewed, with no new candidates. Semgrep scanned 102 files and produced 18 rule matches for review. The flagged contribution workflow checks out the trusted base and parses submitted JSON as data. Trivy found no advisories in the nine direct pinned Python dependencies or the 48 Python packages in the most recent published image (`62fe419660d8bb69353da0d6ce3d03ac2d56cb6f`). The two later source changes are catalog data files and were included in the source scan; no image exists for that later revision. The published base had 236 Debian advisory entries with no fixed version listed by the refreshed database.

No application patch was confirmed in this review. No running instance was changed or deployed.
