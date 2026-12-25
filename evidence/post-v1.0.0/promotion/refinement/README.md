# Post-v1.0.0 docs/media refinement evidence

Scope: separate small docs/media refinement PR. **No runtime, tag, release,
historical evidence or infrastructure change; no external publication; no paid
LLM/GPU/procurement; budget $0.**

| File | What it records |
| --- | --- |
| `presentation-verification.json` | Sizes/hashes of the four compact n8n crops vs preserved full-size originals; mobile-first LinkedIn graphic (1080×1350) and wide alternative (1600×900); 390/360 px mobile legibility review; YouTube thumbnail (1280×720) and 320 px preview; constraints. |
| `linkedin-architecture-mobile-390px.png`, `...-360px.png` | Downscaled test renders of the mobile-first 4:5 graphic. |
| `linkedin-architecture-wide-390px-before.png` | The previous 1600×900 landscape at 390 px, showing why it was not used as the primary mobile attachment. |
| `youtube-thumbnail-320px-preview.png` | Downscaled thumbnail legibility preview. |
| `gitleaks-*.json` | gitleaks runs over refined public materials (0 leaks). |
| `security-scan.json` | Custom secret/PII/private-URL scan over refined/current public materials (0 findings; binary strings checked). |

**Accuracy checks:** hybrid diagram and public docs now separate pre-egress denial
(no provider call, no DTO, no disclosure reserved) from post-egress provider
failure/invalid proposal (approved DTO may already be sent; budget reserved;
local fallback/rejection does not undo disclosure); consent token is required for
every hybrid request and gateway validation is independent of n8n; RAG
`false citations = 0` is scoped to unanswerable sets with answerable extra
citations and one document miss preserved. The DEV article is 1,493 words and no
longer states exact historical spend/residual amounts (links to evidence).

**Preserved artifacts:** full-size n8n originals, v2 video/SRT/VTT/poster/hashes,
`v1.0.0` tag/release, rc.3/rc.4 evidence, baseline video hash.
