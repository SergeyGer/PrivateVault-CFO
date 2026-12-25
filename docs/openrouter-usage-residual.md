# OpenRouter usage residual — USD 0.01252510 (rc.4 review)

**Status: ACCEPTED BY OWNER as a documented unresolved residual (2026-12-25).**
No additional target-key spend since rc.3. The owner reviewed this document,
accepted the residual as documented/unresolved for the current release and
stated that further investigation is not required. The origin is **not**
established; this document does not attribute the residual to another consumer.
The owner separately confirms the account and API key are used exclusively for
PrivateVault CFO and that the owner authorization covers the dedicated project
key only (no account-wide ZDR claim).

## Facts

| Item | Value | Source |
| --- | --- | --- |
| Documented live ledgers (rc.3) | USD 4.15272168 | `evidence/v1.0.0-rc.3/benchmark-repeats/cost_reconciliation.json` |
| Documented absent rc.2 probe ledgers | USD 0.00010760 | same |
| Documented live total | USD 4.15282928 | same |
| Documented direct strict-schema probe | USD 0.00010300 | same; `docs/benchmark-live.md` §7 |
| Account/key usage recorded at rc.3 | USD 4.16545738 | same; key usage = credits total usage |
| **Unexplained residual** | **USD 0.01252510** | `4.16545738 − 4.15293228` |
| rc.3 baseline (2026-12-24T12:12:41Z) | USD 1.40247962 | same |
| Account delta since baseline | USD 2.76297776 | same |
| Approved repeat ledgers since baseline | USD 2.75230128 | same |
| Post-baseline unexplained delta | USD 0.01067648 | same |
| Current key usage (2026-12-25T08:47Z) | USD 4.16545738 | `GET /api/v1/key` (read-only) |
| Current daily usage | USD 0.00 | same |
| Spend above rc.3 recorded usage | USD 0.00 | same |

The rc.2 live smoke (USD 0.02168040) appears to belong to a different key/account
and is not counted toward the residual. The residual has two parts: a
post-baseline unexplained delta of USD 0.01067648 and a pre-baseline difference
implied by the totals; the reconciliation records the combined unexplained
figure of USD 0.01252510.

## What was checked (no paid calls)

* The rc.3 per-run ledgers, cost reconciliation and baseline in
  `evidence/v1.0.0-rc.3/benchmark-repeats/` (visible ledger sums, per-arm costs,
  report/ledger equality, baseline and credits/key equality).
* Current `GET /api/v1/key` (usage, daily/weekly/monthly, limit) with the target
  inference key only; usage is unchanged at USD 4.16545738 and `usage_daily=0`.
* Local runtime key exposure: the target key hash is present only in
  `pvcfo-privacy-gateway`; tracked references are the gateway, scripts,
  benchmark and config files.
* No inference, Management Key, `/credits`, Activity or Billing calls were made.

## Possible causes (not established)

1. Untracked or pre-baseline calls on the target key by the owner/developer
   (usage not present in the documented ledgers).
2. Requests that incurred provider billing without a ledger cost entry
   (transport errors/timeouts/retries).
3. OpenRouter accounting granularity, delayed usage posting or billing
   adjustments not represented in per-call ledgers.
4. Other callers or earlier deployments of the same key. The owner reports none
   known; the API and local inspection cannot prove absence of external use.
5. An earlier smoke or probe not covered by the documented ledgers (the rc.2
   smoke is on a different key/account and is excluded).

## What would resolve it

* An OpenRouter dashboard **Activity/Billing export or invoice line items** for
  the key/account covering 2026-12-23 to 2026-12-24.
* An OpenRouter support statement attributing the difference.
* A read-only Activity/Billing export supplied by the owner; no permanent
  Management Key is required for closure and no paid inference is needed.

## Conclusion

The residual remains **unattributed**. There is no evidence of additional
target-key spend after the rc.3 checkpoint. The owner's exclusivity statement and
the residual's origin are separate facts: key exclusivity can be owner-attested,
while exact attribution of USD 0.01252510 requires provider-side billing
evidence. The residual is recorded as a known limitation for the rc.4 release
record; it does not by itself indicate a second consumer, and it is not used as
evidence that the key is shared.
