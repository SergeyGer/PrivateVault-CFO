# PrivateVault CFO — Wiki Home

PrivateVault CFO is a local-first, privacy-preserving personal CFO reference
implementation: deterministic double-entry ledger, forecasts and scenarios, local
RAG, and a consent-gated hybrid AI path where a separate Financial Privacy
Gateway permits only typed, coarse features. All data in the repository is
synthetic.

**Current release candidate:** `v1.0.0-rc.3` (package `1.0.0rc3`), **not**
`v1.0.0`. The 60-second video (AC-12) is produced and verified; the last
generated acceptance matrix now records **12 PASS, 0 FAIL, 0 BLOCKED,
0 NOT RUN** (AC-12 PASS on the produced and verified video). Re-run
[`scripts/acceptance_matrix.py`](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/scripts/acceptance_matrix.py)
for current counts.

> Repository: <https://github.com/SergeyGer/PrivateVault-CFO> (public; the rc.3
> documentation and evidence tree was not yet pushed at this snapshot).
> Every path below resolves after the Lead pushes the rc.3 tree.

## Status at a glance

| Item | Status |
| --- | --- |
| Acceptance matrix | 12 PASS, 0 FAIL, 0 BLOCKED, 0 NOT RUN |
| Full ingestion / decision trace / fault injection | Executed; see [Release-Traceability](Release-Traceability) |
| Live benchmark repeats | 3/3 complete, AC-09 PASS; documented spend $4.15282928 of $5 |
| Arm E local LLM | Repeat 1 complete (120/120; utility 0.8938); 1/3 repeats; 7B pilot not completed |
| Public demo | AC-11 PASS via ephemeral Cloudflare quick tunnel; not durable |
| Video / social preview | AC-12 PASS: video produced and verified (temporary review link); social artwork produced, GitHub upload pending |
| OpenRouter account/ZDR | Application config passes; account verification FAIL/BLOCKED |
| Host firewall | Not applied |
| Retrieval extended v2 | Best citation precision 0.84; 0/9 unanswerable abstention |

## Start here

These pages are prepared for the Lead to copy into the GitHub Wiki; page-name
links resolve there, while repo paths resolve from the public repository.

* [Architecture](Architecture) — trust boundaries, compiler/gateway split, risk gate.
* [Privacy](Privacy) — masking, DTO construction, disclosure budget and risk gate.
* [Benchmarks](Benchmarks) — frozen mock/replay, live repeats, Arm E and extended retrieval.
* [Demo](Demo) — isolated synthetic demo, public quick-tunnel acceptance and limits.
* [Security](Security) — ST-01–ST-16, egress, secret scan, OpenRouter account actions.
* [Limitations](Limitations) — what is not proven and what must not be claimed.
* [Release-Traceability](Release-Traceability) — AC mapping and evidence index.

## Honest boundaries

No anonymity, differential-privacy, GDPR-certification, air-gap or “zero
leakage” claim is made. Public demo acceptance used an ephemeral tunnel; there
is no durable deployment or per-visitor workspace isolation. The full local-LLM
arm, a durable video host, OpenRouter account verification, the host firewall and
the N8N owner-password rotation remain open. See [Limitations](Limitations).

* [README](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/README.md)
* [Changelog](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/CHANGELOG.md)
* [Acceptance matrix](https://github.com/SergeyGer/PrivateVault-CFO/blob/main/docs/acceptance-matrix.md)
