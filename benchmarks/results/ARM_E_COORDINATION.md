# Arm E coordination (Lead decision, 2026-12-24 14:50 local)

- 7B 12-task dev pilot: DO NOT run now (45–60 min at current contention). The resume killed the in-flight 7B pilot before any record. Document 7B as not completed on dev; cite existing rc.2 7B measurements (qwen2.5:7b-instruct-q4_K_M: ~0.785 tok/s tuned; earlier E attempt timed out at 473 s) and the completed 12-task 3B/4B pilots.
- Selection is frozen on dev: qwen2.5:3b-instruct-q4_K_M (utility 0.9167, p50 73 s) over qwen3:4b-instruct-2507 (0.6875, p50 126 s, 0 valid proposals). 7B existing evidence is slower and did not complete in rc.2.
- Proceed NOW with full 120-task held-out Arm E using 3B, `--repeats 3` with checkpoints/resume; first priority is completing repeat #1 full 120/120. Lead may stop after repeat #1 or #2 due session time; `--assemble-evidence` must then honestly report repeats_completed/3. Prefer `--num-thread 8` (record in frozen config; pilot was 4; quality selection unaffected) to reduce wall time; record CPU/RAM.
- No cloud calls / no external fallback. Preserve raw/checkpoints. Report ETA and coverage.
- 15:25 local: Lead decision = **(A)** stop after repeat 1, assemble honest 1/3 evidence; do not start repeat 2/3. Full repeat 1 (120/120) is the priority; report repeats 1/3 + 7B dev pilot gap.
