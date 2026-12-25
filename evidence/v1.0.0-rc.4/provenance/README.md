# Provenance scaffold — v1.0.0-rc.4 (PENDING FINAL RUN)

This directory is a **scaffold**. It intentionally contains no
`release_provenance.json`, `clean-checkout.json` or PASS result yet.

The final rc.4 commit and complete suite evidence were not ready when this
directory was created; partial rc.4 evidence was still landing. Running
containers were still rc.3 (local) and rc.2 (demo), and the rc.4 images had not
been rebuilt. Do not treat this directory as provenance evidence.

After all workstreams finish and the rc.4 commit is created:

1. Rebuild/restart the rc.4 local and demo images from that commit.
2. From a clean checkout of the commit, run:

   ```bash
   .venv/bin/python scripts/collect_release_provenance.py \
     --release v1.0.0-rc.4 --run-clean-checkout --strict
   ```

3. Confirm the command exits 0 and `release_provenance.json` has
   `"status": "PASS"`, `"tested_equals_committed": true`,
   `"worktree_clean": true` and `"clean_checkout": {"status": "PASS", ...}`.
4. Run the acceptance matrix and the remaining release gates. PV-1305
   provenance is only one of the mandatory gates; AC-01..AC-12 plus RAG-HARD-01,
   PV-1302 Arm E, PV-1301 OpenRouter ZDR and NET-ENFORCE-01 are reported
   separately.

The method, exact commands, artifact list, what is and is not proven, and the
rc.3 evidence equivalence conditions are documented in
[`docs/release-provenance.md`](../../../docs/release-provenance.md).

Expected final artifacts (written by the tools, not by hand):

* `release_provenance.json`
* `provenance-report.md`
* `tested-files.json`
* `preserved-rc3-evidence.json`
* `docker-images.json`
* `models.json`
* `config-hashes.json`
* `skipped-tests.json`
* `clean-checkout.json` / `clean-checkout.md` / `clean-checkout/`
* `manifest.json` / `checksums.sha256`
