# 60-second product video script (AC-12)

**Status (`v1.0.0-rc.2`): NOT PRODUCED.** This is a production
script/storyboard, not a deliverable video. No MP4, SRT, voiceover or public
streaming link exists, and no rc.2 recording has been made. The repository URL is
not yet verified (the specification proposes
`github.com/SergeyGer/privatevault-cfo`; confirm the published URL before
recording), and the final 5 seconds must show the real URL. Record only against
synthetic data and label mock/replay runs as such.

Acceptance target (`AC-12`): 60 ± 2 s, first 5 s describe the problem, final
5 s show the verified repository URL, English voiceover, optional separate
SRT captions, no intrusive burned-in subtitles, clear cursor/focus, consistent
zoom, no secrets or real data. Export MP4 H.264/AAC with a public streaming
link (for example YouTube) and publish this source script with it. Review
mobile playback, audio and every feature claim before publishing.

## 1. Recording setup

* Synthetic profile P10 seeded in a local stack, or the UI dev mock if the
  video clearly labels it as mock. The preferred recording is the real backend
  with a **mock provider** in synthetic data, so screens show real response
  shapes; never record live-provider traffic unless it is separately reviewed
  and the labels are accurate. If the dev mock is used, keep the manifest
  statement visible in the description; do not imply a backend run.
* Keep the "SYNTHETIC DATA" and "MOCK/REPLAY" badges visible in UI shots. Do
  not crop them out. Do not show `.env`, tokens, real names, real account
  numbers, browser profiles or terminal history.
* Use the seeded as-of date (2026-12-22). Avoid showing stale values as if
  they were live.
* Resolution 1920×1080 or 1280×720, 30 fps; clean cursor
  (`--force-device-scale-factor`/OS cursor size), consistent zoom level,
  legible UI text. Record desktop; a brief mobile viewport cut is optional.
* Capture the script to a separate SRT; keep burned-in text minimal and do not
  overlay claims that the UI does not show.

## 2. Timed script

| Time | Visual / action | Voiceover (English) |
| --- | --- | --- |
| 0:00–0:05 | Open on a synthetic statement (visible "synthetic" watermark) or the login/overview background. Title (optional lower-third): **"Your statements. Your ledger. Your machine."** | "Your bank statements hold everything a CFO needs to know about you. Most AI tools ask you to upload the whole story. This one doesn't have to." |
| 0:05–0:16 | Overview screen with synthetic badge, net worth, cash-flow chart, liquidity runway and accounts. Cursor moves across source-date/freshness indicators. Slow zoom to accounts. | "PrivateVault CFO runs on your machine. It turns statements and receipts into a reconciled, double-entry ledger, and labels what is mock or replay." |
| 0:16–0:30 | Advisor: choose Goal feasibility, show Local Only answer; then switch to Strict Hybrid (on a mock-enabled synthetic stack) and click **Preview disclosure**. Point to exact typed features, destination, policy version/digest, disclosure budget, and "mock/replay" label. Do not press "Allow & run" unless the next shot is the mock run. | "Ask a typed question. The local answer is calculated in code. If you choose hybrid, the Privacy Gateway previews exactly what could leave: coarse bands, destination, policy and budget. Nothing is sent until you allow it." |
| 0:30–0:42 | Press **Allow & run** on the mock provider. Show the result with local answer, verification/proposal state and evidence. Cut to the Privacy Inspector decision detail: state, digest, disclosure use, capture panel with authorization redacted. Avoid scrolling past sensitive-looking fixture identifiers. | "The gateway checks schema, consent and disclosure budget, and captures the outbound request. Any proposal returns as typed JSON and is recalculated locally before you see it. No tools. No account actions." |
| 0:42–0:52 | Privacy Inspector decision list (allowed/blocked/degraded/rejected) then Audit Trail trace with "chain valid" and a correlation id. End on Scenario Lab golden preset or a quick local result if time permits. | "Then inspect the decision, see blocked and degraded outcomes, and follow every step in the audit trail. Mock runs stay clearly labelled." |
| 0:52–0:55 | Clean title card over the UI: **"Local by default. Hybrid by consent."** | "Local by default. Hybrid by consent. Evidence over claims." |
| 0:55–1:00 | Final card: repository URL (verified placeholder `github.com/SergeyGer/privatevault-cfo`), project mark, "Synthetic demo · Apache-2.0". No unsupported claims. | "Code, tests and limitations are in the repository." (or silent if the card is held) |

Total scripted voiceover is about 145 words, which fits 60 seconds at a normal
documentary pace. If the read is slower, cut the optional Scenario Lab shot
rather than exceeding 62 seconds.

## 3. Shot list

1. Cold open: synthetic statement/overview background (0:00–0:05).
2. Overview near top, with badges and freshness (0:05–0:16).
3. Advisor local answer (0:16–0:22).
4. Advisor Strict Hybrid disclosure preview (0:22–0:30).
5. Mock run result / verified proposal (0:30–0:36).
6. Privacy Inspector decision and redacted capture (0:36–0:42).
7. Privacy decision list and Audit Trail (0:42–0:52).
8. Local-by-default card (0:52–0:55).
9. Repository URL card (0:55–1:00).

Optional cutaways if space allows: Documents review with evidence; Scenario
Lab golden preset. Do not show a benchmark result that was not generated from
actual evidence. If the benchmark/security lab is unavailable at recording
time, omit it rather than showing dev-mock fixtures as a result.

## 4. Claim checklist for the final edit

- [ ] 60 ± 2 seconds; first 5 s states the problem; last 5 s shows the verified
      repository URL.
- [ ] Every hybrid/mock shot shows the `mock/replay` label; no live-provider
      implication.
- [ ] Synthetic-data badge visible; no real data, names, account numbers,
      tokens or `.env`.
- [ ] "Reconciled ledger", "local calculation", "typed preview", "disclosure
      budget", "capture", "audit chain" and "no tools/account actions" match
      visible evidence or the code in `v1.0.0-rc.2`.
- [ ] No "anonymous", "zero leakage", "air-gapped", "GDPR certified",
      "bank-grade" or unverified accuracy claims.
- [ ] English voiceover clear; optional SRT supplied; no intrusive burned-in
      subtitles.
- [ ] MP4 H.264/AAC, streaming link works, mobile playback tested.
- [ ] Repository URL verified and, if the public demo is shown, the demo host
      and its synthetic/replay labels are accurate.

## 5. Production status

Not produced. No MP4, SRT, voiceover, public streaming link or publication
approval exists in the repository. The screenshots in `docs/screenshots/` are
dev-mock stills and cannot substitute for AC-12. Required before publication:
finalize the repository URL, ensure the demo/recording environment is seeded
and labelled correctly, record and edit, then have the owner review the claim
checklist.
