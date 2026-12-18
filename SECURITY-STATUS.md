# Security status

**Checked:** 2026-12-18 (Eastern)

**Revision reviewed:** `main@8cc888514a93923436ea42792ee63161351cdb66`

Trivy checked pinned Python requirements, Semgrep checked 85 files, and Gitleaks checked 159 commits. Updated PyMuPDF to 2.0.0 for CVE-2026-82035 in [#141](https://github.com/ItsNoted/RDM/pull/141); all 163 isolated Python tests passed. The merged revision is `2f2586f3fd7aa0a7130ae0dd13d726fd090f8696`. Some history and static-analysis findings still need private triage; the production image was not scanned or deployed.

[Container publish #34](https://github.com/ItsNoted/RDM/actions/runs/50319724133) rebuilt the merged revision with PyMuPDF 2.0.0. Both `latest` and the commit-specific tag were published as `sha256:73ae3fbb0489dff0203b9771a803297b236e22366b8ea4346f6c9fe54292bbc2`; the workflow confirmed an anonymous pull of `latest`. No running instance was changed.
