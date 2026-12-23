#!/usr/bin/env python3
"""Generate versioned JSON Schemas and policy YAML from pvcfo.privacy.spec.

Run: python scripts/build_contracts.py
The generated files are committed and reviewed like source; this script keeps
compiler, gateway and documentation aligned on the exact allowlists.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pvcfo.privacy import spec  # noqa: E402

SCHEMA_DIR = ROOT / "schemas"
POLICY_DIR = ROOT / "policies"

DESTINATIONS = [
    {
        "id": "mock",
        "provider": "mock",
        "label": "mock/replay",
        "host": "mock-provider.local",
        "path": "/v1/chat/completions",
        "scheme": "https",
        "models": ["mock-advisor-v1"],
    },
    {
        "id": "deepseek",
        "provider": "deepseek",
        "label": "DeepSeek (live)",
        "host": "api.deepseek.com",
        "path": "/chat/completions",
        "scheme": "https",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    {
        "id": "openrouter",
        "provider": "openrouter",
        "label": "OpenRouter (live)",
        "host": "openrouter.ai",
        "path": "/chat/completions",
        "scheme": "https",
        "models": [
            "openai/gpt-4.1-mini",
            "openai/gpt-4.1",
            "openai/gpt-4o-mini",
            "openai/gpt-4o",
        ],
    },
]

FORBIDDEN_CLASSES = [
    "personal names",
    "account, card, IBAN, BIC/SWIFT or tax identifiers",
    "addresses, email addresses, phone numbers",
    "merchant or counterparty free text",
    "exact balances, exact money amounts, transaction history",
    "raw questions, free text or documents",
    "embeddings, token maps or stable user aliases",
    "URLs, scripts, files or tool instructions",
]


def policy_doc(mode: str) -> dict:
    return {
        "policy_id": mode,
        "policy_version": spec.POLICY_VERSION,
        "mode": mode,
        "purpose": spec.PURPOSE,
        "schema_version": spec.DTO_SCHEMA_VERSION,
        "schema_file": f"outbound_{mode}.schema.json",
        "title": f"PrivateVault CFO {mode.replace('_', ' ').title()} policy",
        "description": (
            "Construct, do not redact. Only fresh typed features constructed from the "
            "local snapshot are permitted; the gateway independently validates schema, "
            "policy digest, consent, destination and disclosure budget."
        ),
        "destinations": DESTINATIONS,
        "intent_fields": {intent: list(fields) for intent, fields in spec.intent_fields(mode).items()},
        "intent_required": {intent: list(fields) for intent, fields in spec.intent_required(mode).items()},
        "forbidden_field_names": list(spec.FORBIDDEN_FIELD_NAMES),
        "forbidden_classes": FORBIDDEN_CLASSES,
        "limits": {
            "max_dto_bytes": 4096,
            "max_array_items": 4,
            "max_object_properties": 6,
            "disclosure_budget": {
                "max_distinct_per_window": 5,
                "window_hours": 24,
                "max_requests_per_window": 30,
            },
            "consent_ttl_seconds": 600,
            "request_ttl_seconds": 300,
            "provider_timeout_seconds": 30,
            "provider_max_retries": 1,
            "provider_backoff_seconds": 0.5,
            "circuit_breaker_failures": 3,
            "circuit_breaker_reset_seconds": 60,
            "request_max_skew_seconds": 30,
        },
    }


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    POLICY_DIR.mkdir(parents=True, exist_ok=True)
    registry = {"schema_version": spec.DTO_SCHEMA_VERSION, "policies": []}
    for mode in ("strict_hybrid", "controlled_hybrid"):
        schema = spec.outbound_dto_schema(mode)
        schema_path = SCHEMA_DIR / f"outbound_{mode}.schema.json"
        schema_path.write_text(json.dumps(schema, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        policy = policy_doc(mode)
        policy_path = POLICY_DIR / f"{mode}.yaml"
        policy_path.write_text(
            yaml.safe_dump(policy, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )
        registry["policies"].append({"id": mode, "file": f"{mode}.yaml", "mode": mode})
    (POLICY_DIR / "registry.yaml").write_text(
        yaml.safe_dump(registry, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    (SCHEMA_DIR / "cloud_proposal.schema.json").write_text(
        json.dumps(spec.cloud_proposal_schema(), indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    print("Generated schemas and policies.")


if __name__ == "__main__":
    main()
