#!/usr/bin/env python3
"""Read-only verification of the allowed OpenRouter models and Azure routes.

Uses the inference key only for GET /api/v1/key and GET /api/v1/models/user;
the public model catalog and provider endpoint metadata are read anonymously.
Never sends an inference request, never reads a Management Key and never stores
a key value. Exit 0 when the allowlisted models are available through Azure and
the canonical-slug mapping is consistent; 2 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV = ROOT / ".env"
DEFAULT_OUTPUT = ROOT / "evidence/v1.0.0-rc.4/security/openrouter_models.json"
DEFAULT_OWNER_EVIDENCE = ROOT / "evidence/v1.0.0-rc.4/security/openrouter_privacy_owner_evidence.json"
APPROVED_MODELS = ("openai/gpt-4.1-mini", "openai/gpt-4.1-nano")
APPROVED_PROVIDERS = ("azure",)
CANONICAL_RE = re.compile(r"^(?P<id>.+)-\d{4}-\d{2}-\d{2}$")


def _fingerprint(value: str) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.is_file():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def _get_json(url: str, key: str | None, timeout: float) -> tuple[int, Any]:
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read().decode("utf-8", errors="replace")[:300]
    except Exception as exc:  # noqa: BLE001 - diagnostic text only
        return 0, f"{type(exc).__name__}: {str(exc)[:200]}"


def _models(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return [item for item in payload["data"] if isinstance(item, dict)]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def verify(
    env: dict[str, str],
    *,
    owner_evidence: dict[str, Any] | None = None,
    fetch: Callable[[str, str | None, float], tuple[int, Any]] = _get_json,
    timeout: float = 30.0,
) -> dict[str, Any]:
    api_key = str(env.get("OPENROUTER_API_KEY") or env.get("PVC_FO_OPENROUTER_API_KEY") or "").strip()
    app_models = sorted(
        item.strip()
        for item in str(env.get("PVC_FO_OPENROUTER_MODEL_ALLOWLIST") or ",".join(APPROVED_MODELS)).split(",")
        if item.strip()
    )
    app_providers = sorted(
        item.strip().lower()
        for item in str(env.get("PVC_FO_OPENROUTER_PROVIDER_ALLOWLIST") or ",".join(APPROVED_PROVIDERS)).split(",")
        if item.strip()
    )
    base = str(env.get("PVC_FO_OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").rstrip("/")
    checks: dict[str, Any] = {}
    generated_at = datetime.now(UTC).isoformat()
    key_status, key_payload = fetch(f"{base}/key", api_key, timeout) if api_key else (0, "no key")
    data = (key_payload.get("data") if isinstance(key_payload, dict) else None) or {}
    target = {
        "fingerprint": _fingerprint(api_key) if api_key else None,
        "masked_label": data.get("label"),
        "workspace_id": data.get("workspace_id"),
        "usage": data.get("usage"),
        "limit": data.get("limit"),
        "limit_reset": data.get("limit_reset"),
        "is_management_key": data.get("is_management_key"),
    }
    checks["target_key"] = {
        "status": "pass" if key_status == 200 and target["masked_label"] and target["workspace_id"] else "fail",
        "http_status": key_status,
        "target": target,
    }

    user_status, user_payload = fetch(f"{base}/models/user", api_key, timeout)
    user_models = _models(user_payload)
    user_ids = sorted(str(item.get("id")) for item in user_models)
    user_canonical = {str(item.get("id")): item.get("canonical_slug") for item in user_models}
    exact_ids = user_ids == app_models
    no_batch = all(":batch" not in item and ":" not in item for item in user_ids)
    checks["models_user"] = {
        "status": "pass" if user_status == 200 and exact_ids and no_batch else "fail",
        "http_status": user_status,
        "returned": user_ids,
        "expected": app_models,
        "exact_allowlist_match": exact_ids,
        "batch_or_alias_variants": [item for item in user_ids if ":" in item],
        "canonical_slugs": user_canonical,
    }

    public_status, public_payload = fetch(f"{base}/models", None, timeout)
    public = _models(public_payload)
    by_id = {str(item.get("id")): item for item in public}
    mapping: dict[str, Any] = {}
    mapping_ok = public_status == 200
    for model in app_models:
        catalog = by_id.get(model)
        user_canonical_slug = user_canonical.get(model)
        catalog_canonical = catalog.get("canonical_slug") if catalog else None
        match = bool(
            catalog
            and user_canonical_slug
            and user_canonical_slug == catalog_canonical
            and CANONICAL_RE.match(str(user_canonical_slug))
            and CANONICAL_RE.match(str(user_canonical_slug)).group("id") == model
        )
        mapping[model] = {
            "in_public_catalog": bool(catalog),
            "canonical_slug": user_canonical_slug,
            "public_canonical_slug": catalog_canonical,
            "canonical_matches_catalog": match,
        }
        mapping_ok = mapping_ok and match
    batch_variants = sorted(
        item_id for item_id in by_id if item_id.startswith(tuple(app_models)) and ":batch" in item_id
    )
    checks["canonical_mapping"] = {
        "status": "pass" if mapping_ok else "fail",
        "mapping": mapping,
        "public_batch_variants_not_allowed": batch_variants,
        "batch_variants_in_key_allowlist": [item for item in batch_variants if item in user_ids],
    }

    providers: dict[str, Any] = {}
    azure_ok = True
    for model in app_models:
        ep_status, ep_payload = fetch(f"{base}/models/{model}/endpoints", None, timeout)
        ep_data = (ep_payload.get("data") if isinstance(ep_payload, dict) else None) or {}
        endpoints = ep_data.get("endpoints") if isinstance(ep_data, dict) else []
        rows = []
        azure_row = None
        for endpoint in endpoints or []:
            if not isinstance(endpoint, dict):
                continue
            row = {
                "provider_name": endpoint.get("provider_name"),
                "tag": endpoint.get("tag"),
                "status": endpoint.get("status"),
                "uptime_last_30m": endpoint.get("uptime_last_30m"),
                "context_length": endpoint.get("context_length"),
            }
            rows.append(row)
            if str(row.get("tag") or "").lower() == "azure" or "azure" in str(row.get("provider_name") or "").lower():
                azure_row = row
        ok = bool(ep_status == 200 and azure_row and azure_row.get("status") == 0)
        azure_ok = azure_ok and ok
        providers[model] = {
            "http_status": ep_status,
            "azure_available": ok,
            "azure": azure_row,
            "providers_observed": rows,
        }
    checks["azure_provider_routes"] = {
        "status": "pass" if azure_ok else "fail",
        "app_provider_allowlist": app_providers,
        "provider_allowlist_matches_approved": app_providers == sorted(APPROVED_PROVIDERS),
        "models": providers,
        "note": "Public endpoint metadata shows available providers; the effective guardrail provider allowlist is owner-attested without a Management Key.",
    }

    target_claim = ((owner_evidence or {}).get("claims") or {}).get("target_key", {}).get("observed", {})
    owner_match = bool(
        target_claim
        and target_claim.get("fingerprint") == target["fingerprint"]
        and target_claim.get("masked_label") == target["masked_label"]
        and target_claim.get("workspace_id") == target["workspace_id"]
    )
    checks["owner_target_match"] = {
        "status": "pass" if owner_match else ("not_provided" if not target_claim else "fail"),
        "owner_evidence_path": str(owner_evidence.get("_source")) if owner_evidence and owner_evidence.get("_source") else None,
        "owner_target_key": target_claim or None,
        "gateway_fingerprint": target["fingerprint"],
    }

    passed = all(
        checks[name]["status"] == "pass"
        for name in ("target_key", "models_user", "canonical_mapping", "azure_provider_routes", "owner_target_match")
    )
    reasons = []
    if not passed:
        for name, check in checks.items():
            if check["status"] != "pass":
                reasons.append(f"{name}: {check['status']}")
    return {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "release": "v1.0.0-rc.4",
        "target_key": target,
        "checks": checks,
        "verdict": "PASS" if passed else "FAIL",
        "verdict_reasons": reasons,
        "scope": "Read-only model availability for the PrivateVault CFO inference key; no inference requests, no Management Key, no paid calls.",
        "caveats": [
            "GET /api/v1/key and GET /api/v1/models/user are key-scoped; they cannot prove the guardrail provider allowlist.",
            "Provider availability is observed from the public catalog; provider allowlist enforcement is owner-attested.",
            "GET /api/v1/models/user lists only the two allowlisted models; batch variants exist in the public catalog but are absent from the key allowlist.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=str(DEFAULT_ENV))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--owner-evidence", default=None)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    env = _load_env(Path(args.env_file))
    owner_path = args.owner_evidence
    if owner_path is None and DEFAULT_OWNER_EVIDENCE.is_file():
        owner_path = str(DEFAULT_OWNER_EVIDENCE)
    owner_evidence: dict[str, Any] | None = None
    if owner_path:
        try:
            owner_evidence = json.loads(Path(owner_path).read_text(encoding="utf-8"))
            owner_evidence["_source"] = owner_path
        except Exception as exc:  # noqa: BLE001
            print(f"owner evidence ignored: {type(exc).__name__}", file=sys.stderr)
    report = verify(env, owner_evidence=owner_evidence, timeout=args.timeout)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(
        f"verdict={report['verdict']} models={report['checks']['models_user']['returned']} "
        f"azure={report['checks']['azure_provider_routes']['status']} -> {output}"
    )
    return 0 if report["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
