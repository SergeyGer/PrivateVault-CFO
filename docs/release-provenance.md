# Release provenance and clean-checkout verification (PV-1305)

> **Status (2026-12-28):** v1.0.0 stable provenance is final (below and in
> `evidence/v1.0.0/provenance/`). **v1.0.1** is the current candidate; its
> provenance must be freshly collected on the final clean commit (no rc.4/v1.0.0
> metrics are carried forward) and recorded in the owner pre-tag report before
> any tag/release. The historical rc.4 provenance/tag remain unchanged.

This document describes how release provenance is collected and how the
clean-checkout release gate is executed (v1.0.0 details below are historical;
use `--release v1.0.1` and explicit evidence namespaces for v1.0.1). It accompanies
[`scripts/collect_release_provenance.py`](../scripts/collect_release_provenance.py)
and
[`scripts/verify_clean_checkout.py`](../scripts/verify_clean_checkout.py).

## v1.0.0 stable release provenance (final)

**PASS** on runtime tested commit `a7d2327c332b74cafd9e8b493129b05cc5c31d35`
(clean-checkout 9/9, 0 skipped, 0 blockers; tested files 1,363/1,363;
images PASS at version `1.0.0`, 12 images / 14 containers; models PASS; rc.3
A–D/F PASS with 14 reviewed changes; `tested_equals_committed=True`; worktree
clean). Evidence: `evidence/v1.0.0/provenance/`; report:
`docs/release-readiness-report.md`; release:
<https://github.com/SergeyGer/PrivateVault-CFO/releases/tag/v1.0.0>.

The final evidence/tag commit (`v1.0.0`) adds provenance/final acceptance/
release notes/docs only; application runtime files equal the tested commit. The
rc.4 tag provenance is archived under
`evidence/v1.0.0-rc.4/provenance-tag-v1.0.0-rc.4/`. Fresh v1.0.0 command (run on
a clean tree after the evidence baseline commit; reviewed changes include the
ReDoS hardening and eight benchmark/evidence-tooling files pinned to the rc.4
namespace):

```bash
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0 --run-clean-checkout --strict \
  --output-dir evidence/v1.0.0/provenance \
  --accept-reviewed-change pvcfo/masking/detectors.py \
  --accept-reviewed-change pvcfo/benchmark/harness.py \
  --accept-reviewed-change pvcfo/benchmark/lab.py \
  --accept-reviewed-change pvcfo/benchmark/live.py \
  --accept-reviewed-change pvcfo/benchmark/reasoning.py \
  --accept-reviewed-change pvcfo/benchmark/security_lab.py \
  --accept-reviewed-change scripts/aggregate_live_repeats.py \
  --accept-reviewed-change scripts/reconcile_openrouter_usage.py \
  --accept-reviewed-change scripts/run_live_benchmark.py \
  --reviewed-change-reason "ReDoS hardening and benchmark/evidence tooling pinned to the rc.4 release-label/evidence namespace for historical reproducibility; no v1.0.0 runtime behavior change."
```

`evidence/v1.0.0/README.md` explains the stable evidence layout (fresh
provenance/acceptance; unchanged rc.4 baseline symlinks; rc.3 fallback for older
risk/detector evidence; v1.0.0 wrapper for the accepted rc.4 video baseline).
The rc.4 section below is retained as historical tooling documentation.

> **Status at tooling completion (2026-12-24).** The final rc.4 commit and the
> complete suite evidence did not exist yet; partial rc.4 security/RAG-gate
> evidence was still landing and the working tree was still receiving the
> PV-1301/PV-1302/PV-1303 changes. The running local stack reported
> `1.0.0rc3` and the demo stack `1.0.0rc2`, so the rc.4 images must be rebuilt
> before the final run. The 7B and bge-m3 models were present. This page and
> `evidence/v1.0.0-rc.4/provenance/` are a scaffold until the final command
> below is run after the commit. Do not treat the scaffold as a PASS.

## 1. Final commands

Run these **after** all workstreams have finished, the rc.4 code and evidence
have been committed, and the rc.4 local/demo images have been rebuilt from that
commit and their stacks restarted:

```bash
# Check that the release commit is clean.
git status --short

# One command: clean-checkout release gate + provenance report.
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0-rc.4 --run-clean-checkout --strict
```

The one command invokes `scripts/verify_clean_checkout.py` first (into the same
`evidence/v1.0.0-rc.4/provenance/` directory), then merges
`clean-checkout.json` into `release_provenance.json`. `--strict` returns
non-zero if the tested files differ from the commit, the worktree has
unapproved dirty paths, the clean-checkout gate is not PASS, any required
image/model/config/rc.3-equivalence check is not PASS, or any skipped test is
unexplained.

Optional suites:

```bash
# Include E2E against the running rc.4 demo stack (credentials are read from
# the named environment variables or the options, never from .env).
E2E_BASE_URL=http://127.0.0.1:28000 E2E_USERNAME=... E2E_PASSWORD=... \
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0-rc.4 --run-clean-checkout --clean-checkout-e2e --strict

# Also run the optional deterministic mock benchmark from the clean tree.
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0-rc.4 --run-clean-checkout --clean-checkout-benchmark --strict
```

The clean-checkout gate can also be run on its own, and the provenance tool can
merge an existing report from the same directory:

```bash
.venv/bin/python scripts/verify_clean_checkout.py \
  --release v1.0.0-rc.4 --commit HEAD
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0-rc.4 --strict
```

A dry run must not write into `evidence/`:

```bash
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0-rc.4 --output-dir /tmp/pvcfo-provenance --dry-run
```

The script refuses `--dry-run` when the default evidence report directory is
the target. `--dry-run` never counts as release evidence.

## 2. Clean-checkout isolation

`verify_clean_checkout.py` proves that the release-gate suites were run from
the target commit, not from the working tree:

1. It resolves the target ref to a full commit and creates a temporary
   directory outside the repository.
2. It runs `git clone --no-hardlinks --no-tags` from the repository and checks
   out the target commit detached. A clone copies committed objects only; it
   does not copy modified or untracked worktree files.
3. It verifies before the tests that `HEAD` equals the target commit, the
   working-tree and index diffs are empty, and there are no untracked files.
4. It runs tests with `cwd=<clean checkout>` and
   `PYTHONPATH=<clean checkout>` using the **existing `.venv`** (no dependency
   installation). `PYTHONDONTWRITEBYTECODE=1` avoids bytecode writes. Tests
   that exercise the local integration stack may call loopback services
   (Qdrant/Ollama); see the runtime-service-credentials note below.
5. A preflight imports `pvcfo`, `pvcfo.benchmark.live`,
   `pvcfo.benchmark.reasoning` and `pvcfo.privacy.compiler` and asserts that
   `pvcfo.__file__` is under the clone and that no loaded `pvcfo.*` module
   comes from the main worktree. The report records `sys.path`,
   `pvcfo_file`, the module count and `worktree_source_modules` (expected
   empty).
6. It runs the release-gate suites from the clone and writes per-suite logs,
   JUnit and `clean-checkout.json` under the report directory.
7. It removes the clone by default (`--keep-checkout` keeps it for diagnosis).
   Test-generated files in the temporary clone are not release source files.

The default required suites are:

| Suite | Command from the clone |
|---|---|
| `lint` | `ruff check .` plus `python -m compileall -q pvcfo services scripts tests` |
| `static` | `python scripts/dev_static_checks.py` |
| `web_build` | `npm run build` in `apps/web` (required because security ST-07 checks the built UI bundle) |
| `unit` | `pytest tests/unit -q` |
| `integration` | `pytest tests/integration -q` |
| `security` | `pytest tests/security -q` |
| `acceptance` | `pytest tests/acceptance -q` |
| `benchmark_tests` | `pytest tests/benchmark -q` |
| `rag` | discovered RAG-gate pytest files and/or `evidence/<release>/metrics/rag_hard_gate.json` checked with the target commit's `acceptance_matrix._rag_hard_evaluate` |

Optional: `e2e` (Playwright against the running demo stack; the Playwright
`node_modules` dependency directory is symlinked from the main worktree, while
the specs come from the clone) and `benchmark_mock` (`run_benchmark.py
--no-retrieval`). E2E credentials are read only from `E2E_USERNAME/E2E_PASSWORD`
or the explicit options, never from `.env`.

`web_build` reuses `apps/web/node_modules` from the main worktree via a
temporary symlink inside the clone, while the TypeScript/Vite source comes from
the clone. The runner refuses to run `npm ci`/network installs from the
clean-checkout gate. If the dependency directory is absent, the suite is
skipped and the clean gateway cannot be PASS because security ST-07 needs the
built bundle.

**Runtime service credentials.** Tests that exercise the running integration
stack need the same non-source service configuration as the worktree (for
example `PVC_FO_QDRANT_API_KEY`). The clean runner therefore loads the worktree
`.env`, when present, into the test subprocess environment. It does not copy
`.env` into the clone, does not include it in the clean-checkout source proof,
and records the path, that it was used, the number of keys loaded, the override
names, the paid-provider-key names removed and the count of secret values
redacted from logs — never values. The runner overrides `PVC_FO_PROFILE=test`,
`PVC_FO_AS_OF_DATE=2026-12-22`, temporary data-directory/database URLs and
paid-cloud flags (`PVC_FO_LIVE_CLOUD_ENABLED=false`, `PVC_FO_CLOUD_PROVIDER=mock`,
`PVC_FO_WORKER_ENABLED=false`) and removes real paid LLM provider keys from the
test environment, so the clean run uses temporary state and cannot make a paid
cloud call. Known secret values loaded from `.env` (keys whose names contain
`KEY`, `TOKEN`, `SECRET`, `PASSWORD` or `SALT`) are redacted from the captured
suite logs before they are written. Pass `--no-env-file` to disable the `.env`
load or `--env-file PATH` to select another file.

`clean_checkout.status` is **PASS**, **INCOMPLETE** (a required suite was
skipped) or **FAIL**. The acceptance matrix reads
`clean_checkout.status`; only **PASS** satisfies PV-1305.

The `rag` suite is required. It is PASS when either (a) RAG-gate pytest files
exist and pass and/or the frozen `rag_hard_gate.json` evidence passes the
target commit's gate logic, or (b) both are present and pass. If PV-1303
delivers the evidence file without pytest coverage, the evidence check still
runs; if it delivers tests but the evidence file is not committed, the clean
checkout cannot validate the gate. The final commit must contain whichever
artifact the acceptance matrix uses (`evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json`).

## 3. What `collect_release_provenance.py` records

The final report is `evidence/v1.0.0-rc.4/provenance/release_provenance.json`.
It is the machine-readable object consumed by
`scripts/acceptance_matrix.py` for the PV-1305 gate. Its key fields include
`commit`, `worktree_clean`, `tested_equals_committed`,
`tested_file_hash_mismatches`, `clean_checkout`, `images`, `models`,
`config_hashes`, `preserved_rc3_cloud_evidence`, `skipped_tests` and
`blockers`.

### 3.1 Git and tested files

* Target commit, current HEAD, branch, commit subject/author metadata and the
  commit tree.
* Worktree status with allowed provenance-output paths separated from
  unapproved dirty paths.
* `tested-files.json`: SHA-256 of every file in the tested runtime/tooling/
  test/fixture scope, its git blob SHA-1, the committed content SHA-256 and
  the blob SHA-1, and a per-file `match`/`modified`/`missing`/`extra` status.
  The scope is: `pvcfo/**`, `services/**`, web source and package/config files,
  `workflows/**`, `policies/**`, `schemas/**`, `datasets/synthetic/**`,
  `scripts/**`, `infra/**`, `tests/**`, `.github/workflows/**`, compose files,
  `pyproject.toml`, `.env.example`, `.dockerignore` and `Makefile`.
* `tested_equals_committed` is true only when every target-scope file matches
  the commit blob and no extra/untracked runtime file exists. This is the
  "tested runtime == released commit" proof. Docs, evidence and other
  non-runtime files are not part of this scope.
* Worktree cleanliness is separate: it additionally requires no unapproved
  dirty/untracked path outside the allowed provenance output.

### 3.2 Docker and model identity

* Running `pvcfo`-related containers: compose project/service, container ID,
  image name, image ID, repo tags, repo digests, health/status and compose
  labels.
* Running container package version for the `api`, `masking-api` and
  `privacy-gateway` services, compared with the version derived from the
  release (`v1.0.0-rc.4` -> `1.0.0rc4`). `docker-images.json` holds the full
  detail; `images` in `release_provenance.json` is the compact form.
* `docker provenance` is PASS only when Docker is available, core running
  services are present, and every checked core container reports the expected
  package version. A stale image (for example rc.3/rc.2 containers during the
  rc.4 cycle) is a blocker, not a warning.
* Ollama `/api/version` and `/api/tags`: required model names, digests, sizes
  and aliases. Required models are `qwen2.5:3b-instruct-q4_K_M`,
  `qwen3:4b-instruct-2507`, `qwen2.5:7b-instruct-q4_K_M` and `bge-m3:latest`
  with the digests recorded in `models.json`. Missing models or digest
  mismatches are blockers.

### 3.3 Config, policy, prompt and env hashes

`config-hashes.json` and the compact `config_hashes` record:

* policies (`policies/*.yaml`) with registry/policy metadata;
* JSON schemas (`schemas/*.json`);
* the frozen risk thresholds (`pvcfo/privacy/risk_thresholds.json`), including
  its `version` and `freeze.config_sha256`, and whether it matches the rc.3
  frozen risk file;
* prompt source digests for the live benchmark, reasoning benchmark and
  gateway validation prompt, plus the live model/provider/temperature/seed/
  output/template constants and comparison with the rc.3 frozen live config;
* benchmark/live frozen config from
  `evidence/v1.0.0-rc.3/benchmark-repeats/aggregate.json`, with a canonical
  hash;
* `.env.example` SHA-256 and **key names only** (sorted, with a key-list hash).
  `.env` values are never read or recorded; the report records only whether a
  `.env` file exists.

### 3.4 Preserved rc.3 live-cloud evidence

`preserved-rc3-evidence.json` records per-file SHA-256 and a tree digest for
the whole `evidence/v1.0.0-rc.3/` tree, plus checksum verification for the
top-level and `benchmark-repeats`, `arm-e`, `reasoning` and `benchmark`
checksum files. The tree digest is SHA-256 over sorted
`<relative-path>\0<file-sha256>\n` lines.

The equivalence check compares the current worktree against the rc.3 release
commit (`release: v1.0.0-rc.3`) for the live A–D/F dependency set: all
`pvcfo/**` except the intentionally changed `pvcfo/benchmark/arm_e.py`, the
live runner/aggregator/reconciler scripts, the strict/controlled policy files,
the three schemas, and all `datasets/synthetic/corpus_v1/**` files. It
classifies each path as identical, release-label-only, a pinned reviewed
change, or review-required. It also verifies the corpus manifest/canonical
manifest hashes, all 994 manifest-listed corpus files, the advisory task count
and the 120 task IDs digest (`7e9ec056...`) against the rc.3 frozen config.

At tooling completion the reviewed-change pins were:

| Path | Pinned SHA-256 | Why it does not change the live A–D/F path |
|---|---|---|
| `pvcfo/rag/retrieval.py` | `e265f4d9...` | optional `query_vector`/`source` fields; default calls and scoring do not use them |
| `pvcfo/rag/gate.py` | `d2d31a4f...` | deterministic evidence gate; invoked only for `evidence_retrieval` questions |
| `pvcfo/advisor/service.py` | `6779c310...` | typed advisory intents take the legacy evidence path |
| `pvcfo/api/routes/rag.py` | `d70e15a6...` | new `/v1/rag/answer` route; not called by the isolated live runner |
| `pvcfo/benchmark/rag_hard.py` | `63d7b47f...` | new RAG-HARD evaluator; not imported by `live.py`/`harness.py` |

All 120 frozen advisory questions classify to their six typed intents, not to
`evidence_retrieval`, so the gate is not entered by the A–D/F live task path.
`pvcfo/benchmark/arm_e.py` and `scripts/run_arm_e.py` changed for the rc.4 Arm
E repeats/7B pilot and are deliberately outside the A–D/F equivalence claim;
rc.3 Arm E evidence is preserved as historical evidence but rc.4 Arm E is
owned by PV-1302. The reasoning benchmark source changes are release-label
only and its dataset is verified separately.

These pins are hashes of the working tree at review time. If PV-1303 changes
any pinned file further, the collector reports `review_required` and the
review must be repeated; do not silently update the pins without inspecting the
diff. After a review, the caller can record an explicit acceptance without
editing the script:

```bash
.venv/bin/python scripts/collect_release_provenance.py \
  --release v1.0.0-rc.4 --run-clean-checkout --strict \
  --accept-reviewed-change pvcfo/rag/retrieval.py \
  --reviewed-change-reason "reviewed final rc.4 diff; default live A-D/F path unchanged"
```

The accepted path's current SHA-256 and the reason are recorded in
`preserved-rc3-evidence.json` and `reviewed_change_overrides` in
`release_provenance.json`. This is an explicit review record; it does not make
an unreviewed change invisible. The rc.3 `run_methodology.json` records an
intermediate `live.py` hash (`89aba81c...`) that predates the rc.3 release
commit; the rc.3 release commit and the `benchmark-repeats` aggregate hashes
are the canonical reference. This is recorded as a note, not a failure.

### 3.5 Skipped tests

`skipped-tests.json` records the rc.3 baseline and any rc.4 evidence/
clean-checkout skips. The rc.3 baseline is:

* unit: `tests.unit.test_rag_embeddings::test_fastembed_without_dependency_is_a_typed_config_error`
  — fastembed is installed; optional live model loading is covered manually;
* integration: `test_active_egress_suite_passes_against_live_stack` — needs
  `PVC_FO_RUN_ACTIVE_EGRESS=1` and a running Compose stack;
* integration: `test_real_ollama_embedding_outbox_and_reranked_retrieval` —
  local Ollama was not reachable at the configured `http://docker.internal`;
* integration: `test_live_n8n_workflows_active_when_requested` — needs
  `PVC_FO_N8N_LIVE_TEST=1`.

Any rc.4 skip whose node id is not in the baseline is reported as
`unexplained` and is a blocker. Baseline skips that no longer appear (for
example because Ollama is reachable) are recorded as resolved, not as a
failure. A suite-level skip without a reason is also unexplained.

## 4. What the provenance report proves, and what it does not

**Proven (when strict exits 0):**

* The target commit is identified, the clean checkout was made from it, and
  the release-gate suites passed from that checkout.
* The tested runtime/tooling/fixture files in the working tree match the
  committed blobs; no untracked runtime file is present.
* The running core containers report the rc.4 package version and their image
  IDs/tags/digests were recorded; required local models are present with the
  expected digests.
* Policy, schema, prompt, risk-threshold and benchmark/live config hashes are
  recorded; `.env.example` keys are recorded without values.
* The rc.3 live-cloud evidence trees and checksums are preserved and the
  A–D/F runtime/policy/fixture equivalence check holds for the pinned reviewed
  changes.

**Not proven:**

* Docker image reproducibility from the commit. The image ID identifies the
  running image; it does not prove a bit-for-bit reproducible build. Rebuild
  the rc.4 images from the committed tree and record their IDs, as the final
  command requires.
* Full host/kernel/hardware/dependency reproducibility. The report records
  platform, Python, Docker, Git and tooling versions; it does not freeze the
  host.
* Cloud-provider behaviour, account-level ZDR or OpenRouter management
  settings. Those are the separate PV-1301 gate, not PV-1305.
* Arm E's three repeats and 7B pilot (PV-1302), RAG-HARD-01 thresholds and
  evidence (PV-1303), or network enforcement (NET-ENFORCE-01). The provenance
  tool records rc.3 evidence and skips; it does not mark those gates PASS.
* The truth of the benchmark expectations, external validity, human/LLM
  judging, or the independently audited methodology. See
  [`benchmark-methodology.md`](benchmark-methodology.md).
* That skipped tests would pass if enabled. Their baseline explanations are
  recorded, not converted into passes.

Evidence checksums prove integrity of the recorded bytes, not the correctness
of the underlying result.

## 5. AC-01..AC-12 versus additional mandatory release gates

`scripts/acceptance_matrix.py` reports AC-01..AC-12 separately from the
additional mandatory release gates:

* **AC-01..AC-12** are the acceptance-criteria assessment over the selected
  evidence and suite artifacts.
* **RAG-HARD-01** is the mandatory evidence-grounding/abstention gate from
  PV-1303; it is evaluated from
  `evidence/<release>/metrics/rag_hard_gate.json` and reported separately.
* **PV-1302-ARM-E** is the mandatory Arm E 3-repeat + 7B dev-pilot gate.
* **PV-1301-OPENROUTER-ZDR** is the effective provider/ZDR/logging gate.
* **PV-1305-PROVENANCE** is this provenance/clean-checkout gate (the
  acceptance matrix reads `release_provenance.json`).
* **NET-ENFORCE-01** is the deployment-specific network-enforcement gate.

A 12/12 AC count does not authorize `v1.0.0`; the additional gates are reported
separately and owner approval is still required. The provenance report is not
an AC and does not replace any of these gates. `release_provenance.json` is
written in the shape the acceptance matrix reads: in particular it provides
`tested_equals_committed`, `worktree_clean`, `clean_checkout.status`,
`images`, `models`, `config_hashes`, `preserved_rc3_cloud_evidence` and
`skipped_tests`.

At the time this tooling was written, the acceptance matrix's PV-1305
predicate consumed `tested_equals_committed` and `clean_checkout.status`; the
other provenance fields were displayed as gate metrics, not part of that
predicate. The collector still treats image/model/equivalence/skip problems as
blockers, and `--strict` fails on them. If the Lead wants those additional
conditions to be hard PV-1305 gate conditions, the acceptance matrix must be
updated separately (this workstream did not edit `acceptance_matrix.py`).

## 6. Artifacts

Under `evidence/v1.0.0-rc.4/provenance/` after the final run:

* `release_provenance.json` — machine-readable report for the acceptance matrix;
* `provenance-report.md` — human-readable summary;
* `tested-files.json` — per-file tested-vs-commit hashes;
* `preserved-rc3-evidence.json` — rc.3 evidence tree/per-file hashes and
  equivalence detail;
* `docker-images.json`, `models.json`, `config-hashes.json`,
  `skipped-tests.json`;
* `clean-checkout.json`, `clean-checkout.md` and `clean-checkout/` — clean
  checkout suite logs/JUnit;
* `clean-checkout-invocation.log` when the collector invoked the clean runner;
* `manifest.json` and `checksums.sha256` — artifact manifest and checksums.

The static scaffold README in that directory explains the pending final run.
Do not create a `release_provenance.json` manually; the collector writes it
from measured data.

The provenance tools do **not** rewrite files outside the provenance directory.
After the final provenance run, the release-level aggregate manifest and
`evidence/v1.0.0-rc.4/checksums.sha256` should be regenerated by the Lead
(for example with `scripts/assemble_evidence.py --release v1.0.0-rc.4`) so the
new `provenance/` artifacts are covered; otherwise the integrity check may
report them as unlisted.
