# PV-1104 local AI evidence

Environment: CPU-only VPS, AMD EPYC (`AMD EPYC Processor (with IBPB)`), 12
vCPUs, 47 GiB RAM, Ollama 0.40.25 on `127.0.0.1:11434`. Detailed machine/model
metadata is in `environment.json`; measured requests, memory observations and
tuning notes are in `inference.json`.

## Models

* `bge-m3:latest` — embedding, 1024-d, F16, 1,157,672,605 bytes (Ollama
  library).
* `qwen2.5:7b-instruct-q4_K_M` — chat, 7.62B parameters, Q4_K_M, 4,683,076,291
  bytes. The Hugging Face mirror
  `hf.co/bartowski/Qwen2.5-7B-Instruct-GGUF:Q4_K_M` was also provisioned while
  the official pull was being retried.
* Both endpoints were exercised against local Ollama; no cloud key, model or
  network call is used by these measurements. The only non-local calls in
  provisioning were the model downloads themselves.

## Observed results

| Check | Server | Options | Result |
| --- | --- | --- | --- |
| bge-m3 embed, shared 11434 | `127.0.0.1:11434` | defaults | 1 text, 111.2 s, 1024-d |
| bge-m3 embed, default runner | dedicated 11437 | `num_ctx=512, num_batch=32` | 3 texts, 292.846 s (~76 s/text); 65.71 s load |
| bge-m3 embed, CPU-tuned | dedicated 11443 | `num_thread=2, num_ctx=1024, num_batch=256` | 2-text batch 2.19 s; single 1.97 s |
| qwen2.5 chat, default runner | dedicated 11437 | `num_ctx=512, num_batch=32` | `Ready`; total 309.178 s, 2 eval tokens in 50.761 s = 0.04 tok/s |
| qwen2.5 chat, CPU-tuned | dedicated 11444 | `num_thread=2, num_ctx=512, num_batch=256` | `Ready`; load 112.173 s, 2 eval tokens in 2.548 s = 0.785 tok/s; a second short request peaked at 4,681,504 KiB runner RSS |

The shared 12-thread Ollama runner was pathologically slow for this
CPU-only host. Passing Ollama request option `num_thread=2` (and a reduced
context/batch) made both models usable. The full P09/P10 retrieval evaluation
uses `num_thread=2, num_ctx=1024, num_batch=384` (the longest seeded document
chunk tokenizes to 331 tokens) and a dedicated local Ollama instance on
`127.0.0.1:11443`; the frozen JSON report records this configuration.

Memory: `/api/ps` reported 1,167,966,861 bytes for loaded bge-m3 and
4,783,907,798 bytes for loaded qwen2.5 (0 VRAM; CPU only). `ps` observed the
bge runner at ~1,287,280 KiB RSS and the qwen runner peaked at 4,681,504 KiB
RSS. `free -b` at the snapshot reported 35,979,871,304 bytes available.

## Offline validation

`offline-validation.json` records a local RAG/embedding/chat run with cloud API
keys cleared, `PVC_FO_LIVE_CLOUD_ENABLED=false`, `PVC_FO_CLOUD_PROVIDER=mock`,
`local_llm_provider=ollama`, and `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` pointed
at the closed local port `127.0.0.1:9` (`NO_PROXY` keeps localhost reachable).
The dead-proxy probe was refused, while local bge-m3 returned a 1024-d vector
(norm 1.0, 1.799 s), `search_hybrid_reranked` returned one transaction and one
document for the smoke query, and local qwen2.5 `/api/chat` returned HTTP 200
`Ready`. Result: `all_local_ok=true`. The existing egress evidence under
`evidence/v1.0.0-rc.2/egress/` independently confirms that the running
containers cannot reach external networks directly.

## Retrieval evaluation

The full P09/P10 bge-m3 retrieval-only evaluation is recorded in
`evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json`: transaction
Recall@10 1.0 / citation precision 1.0; document Recall@10 1.0 / citation
precision 1.0 (document expected-set recall 0.9417 because scanned/receipt OCR
documents were skipped); zero cross-profile violations. The collection
`pvcfo_chunks_bge_v1` has 2361 points (1024-d) and the hashing collection
`pvcfo_chunks_v1` was left untouched.
