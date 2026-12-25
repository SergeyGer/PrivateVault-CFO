# Clean-checkout release gate — v1.0.0-rc.4

- Commit: `816a6e61dddc05814c1c0db5a558875589673592` (ci: fix rc.4 lint findings and build web assets for ST-07 security job)
- Generated: 2026-12-25T07:38:40+00:00
- Status: **PASS**
- Required suites: lint, static, web_build, unit, integration, security, acceptance, benchmark_tests, rag
- Selected suites: lint, static, web_build, unit, integration, security, acceptance, benchmark_tests, rag
- Isolation verified: True
- Package version: 1.0.0rc4 (expected 1.0.0rc4, match=True)

## Suites

| Suite | Required | Status | Tests | Failures | Errors | Skipped | Duration (s) |
|---|---:|---|---:|---:|---:|---:|---:|
| lint | yes | passed | 0 | 0 | 0 | 0 | 2.287 |
| static | yes | passed | 0 | 0 | 0 | 0 | 1.972 |
| web_build | yes | passed | 0 | 0 | 0 | 0 | 47.34 |
| unit | yes | passed | 529 | 0 | 0 | 1 | 249.566 |
| integration | yes | passed | 46 | 0 | 0 | 3 | 42.793 |
| security | yes | passed | 30 | 0 | 0 | 0 | 50.348 |
| acceptance | yes | passed | 7 | 0 | 0 | 0 | 110.709 |
| benchmark_tests | yes | passed | 51 | 0 | 0 | 0 | 18.372 |
| rag | yes | passed | 19 | 0 | 0 | 0 | 7.242 |

- Passed: 9
- Failed: 0
- Skipped: 0
- Required skipped: none

## Isolation

- Clone path: `/tmp/pvcfo-clean-v1.0.0-rc.4-c34cotv6/repo`
- Removed after run: True
- `pvcfo` imported from: `/tmp/pvcfo-clean-v1.0.0-rc.4-c34cotv6/repo/pvcfo/__init__.py`
- Worktree source modules loaded: 0
- Pre-test untracked runtime files: 0
- Worktree .env used for service credentials: True (keys=57, values not recorded)

## Notes

- The clean clone is removed after the run unless --keep-checkout is used; suite logs and JUnit files remain under the report directory.

## Skipped tests
- unit:tests.unit.test_rag_embeddings::test_fastembed_without_dependency_is_a_typed_config_error — fastembed is installed; optional live model loading is covered manually
- integration:tests.integration.test_active_egress::test_active_egress_suite_passes_against_live_stack — set PVC_FO_RUN_ACTIVE_EGRESS=1 with a running Compose stack
- integration:tests.integration.test_rag_ollama::test_real_ollama_embedding_outbox_and_reranked_retrieval — local Ollama is not reachable at http://docker.internal: ConnectError
- integration:tests.integration.test_workflows::test_live_n8n_workflows_active_when_requested — live n8n check disabled (set PVC_FO_N8N_LIVE_TEST=1 to enable)
