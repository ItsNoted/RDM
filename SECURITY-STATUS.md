# Security status

**Checked:** 2026-12-18 (Eastern)

**Revision reviewed:** `main@8cc888514a93923436ea42792ee63161351cdb66`

Trivy checked pinned Python requirements, Semgrep checked 85 files, and Gitleaks checked 159 commits. Updated PyMuPDF to 2.0.0 for CVE-2026-82035 in [#141](https://github.com/ItsNoted/RDM/pull/141); all 163 isolated Python tests passed. The merged revision is `2f2586f3fd7aa0a7130ae0dd13d726fd090f8696`. Some history and static-analysis findings still need private triage; the production image was not scanned or deployed.
