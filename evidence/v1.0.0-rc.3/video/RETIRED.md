# Retired rc.3 video review helper

`range-server.py` was a temporary local byte-range review server used during
the v1.0.0-rc.3 video acceptance. It is **not needed in the current branch** and
was removed in v1.0.1 to retire the historical `py/path-injection` CodeQL
alerts on that file. It is **not running** and must not be started from this
copy.

* **Immutable historical original:** [`evidence/v1.0.0-rc.3/video/range-server.py` at tag `v1.0.0-rc.3`](https://github.com/SergeyGer/PrivateVault-CFO/blob/v1.0.0-rc.3/evidence/v1.0.0-rc.3/video/range-server.py)
  (tag commit `f85f943ee48aabe104e41589f6677966e32a8378`; SHA-256 `312eb1a47efb4498983173a6d028d5e9288b8d19de9aabddeff67e321631e815`).
* **Current branch:** the file is absent. Historical rc.3 evidence remains
  otherwise unchanged; the current-branch `video/README.md`, `video/manifest.json`,
  `video/checksums.sha256` and root `checksums.sha256` were updated to describe
  the current composition (retired helper + this notice). The immutable tag
  remains the authority for the original rc.3 evidence set.
* **Why:** the rc.3 helper predates the fixed allowlist in
  `evidence/v1.0.0-rc.4/video/range-server.py`; the rc.4 helper and its
  regression tests remain the supported review-helper implementation for
  historical rc.4/media work. No durable public review server is required.
* **v1.0.1 triage:** `docs/security-triage-v1.0.1.md`; Issue #18.

Do not copy run commands for the retired helper back into active docs.
