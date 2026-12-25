# Release provenance — v1.0.0

- Commit: `a7d2327c332b74cafd9e8b493129b05cc5c31d35`
- Branch: `main`
- Generated: 2026-12-25T13:52:15+00:00
- Mode: **final**
- Status: **PASS**
- Tested runtime == commit: **True**
- Worktree clean (excluding allowed provenance outputs): **True**

## Clean checkout

- Status: **PASS**
- Commit: `a7d2327c332b74cafd9e8b493129b05cc5c31d35`
- Package version: 1.0.0 (expected 1.0.0)
- Isolation verified: True
- Required suites: lint, static, web_build, unit, integration, security, acceptance, benchmark_tests, rag
- Suite statuses: {"acceptance": "passed", "benchmark_tests": "passed", "integration": "passed", "lint": "passed", "rag": "passed", "security": "passed", "static": "passed", "unit": "passed", "web_build": "passed"}

## Runtime images and models

- Docker status: **PASS**; running pvcfo containers: 14; images: 12
- Container version mismatches: 0
- Ollama status: **PASS**; version: 0.40.25
- Required model issues: missing=[] digest_mismatches=[]

## Preserved rc.3 evidence

- Status: **PASS**
- Reference commit: `f85f943ee48aabe104e41589f6677966e32a8378`
- Live-cloud checksum verification: True
- A-D/F equivalence checked: 1133
- A-D/F review required: []
- A-D/F reviewed changes: ['pvcfo/advisor/service.py', 'pvcfo/api/routes/rag.py', 'pvcfo/benchmark/harness.py', 'pvcfo/benchmark/lab.py', 'pvcfo/benchmark/live.py', 'pvcfo/benchmark/rag_hard.py', 'pvcfo/benchmark/reasoning.py', 'pvcfo/benchmark/security_lab.py', 'pvcfo/masking/detectors.py', 'pvcfo/rag/gate.py', 'pvcfo/rag/retrieval.py', 'scripts/aggregate_live_repeats.py', 'scripts/reconcile_openrouter_usage.py', 'scripts/run_live_benchmark.py']

## Skipped tests

- Comparison source: evidence/v1.0.0
- Unexplained skips: 0
- rc.3 baseline skips are environment/optional-integration skips: unit:tests.unit.test_rag_embeddings::test_fastembed_without_dependency_is_a_typed_config_error (fastembed is installed; optional live model loading is covered manually); integration:tests.integration.test_active_egress::test_active_egress_suite_passes_against_live_stack (set PVC_FO_RUN_ACTIVE_EGRESS=1 with a running Compose stack); integration:tests.integration.test_rag_ollama::test_real_ollama_embedding_outbox_and_reranked_retrieval (local Ollama is not reachable at http://docker.internal: ConnectError); integration:tests.integration.test_workflows::test_live_n8n_workflows_active_when_requested (live n8n check disabled (set PVC_FO_N8N_LIVE_TEST=1 to enable)). Compared against evidence/v1.0.0: 4 baseline skip(s) reproduced, 0 new/unexplained skip(s).

## Blockers

- none

## Artifacts

- `release_provenance.json` — machine-readable report used by the acceptance matrix
- `tested-files.json` — per-file worktree vs target-commit hashes
- `preserved-rc3-evidence.json` — rc.3 evidence tree and equivalence detail
- `docker-images.json`, `models.json`, `config-hashes.json`, `skipped-tests.json`
- `manifest.json` + `checksums.sha256` — artifacts and checksums
- `clean-checkout.json` + `clean-checkout/` — clean-checkout suites/logs/JUnit

Method and limitations: `docs/release-provenance.md`.
