#!/usr/bin/env python3
"""Run PV-1204 Arm E: dev pilot, full held-out repeats and evidence assembly.

The runner is local-only.  It never instantiates the OpenRouter client, clears
the API key in an in-memory settings copy, and points every model call at the
explicit loopback Ollama URL.  The frozen config, selected model digest, prompt
digests, per-task raw JSONL and repeat checkpoints are preserved.

Examples:
  python scripts/run_arm_e.py --pilot-models qwen2.5:3b-instruct-q4_K_M,qwen3:4b-instruct-2507
  python scripts/run_arm_e.py --resume --repeats 3 --repeat-index 2
  python scripts/run_arm_e.py --resume --repeats 3 --repeat-index 3 --allow-endpoint-variation
  python scripts/run_arm_e.py --resume --import-reference-pilot-root <7b-root>
  python scripts/run_arm_e.py --resume --repeats 3 --assemble-evidence
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.arm_e import (  # noqa: E402
    DEV_PILOT_TASKS,
    PILOT_MODELS,
    REQUIRED_REPEATS,
    LocalModelConfig,
    import_reference_pilot,
    read_model_selection,  # noqa: E402
    run_dev_pilot,
    run_heldout_repeats,
    write_evidence,
)
from pvcfo.benchmark.corpus import load_corpus  # noqa: E402
from pvcfo.config import reload_settings  # noqa: E402

LIST_ROOT = ROOT / "benchmarks" / "results"
EVIDENCE_ROOT = ROOT / "evidence" / "v1.0.0-rc.4" / "arm-e"


def _csv(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _config_from_freeze(
    root: Path, model: str, base_url: str | None = None
) -> LocalModelConfig:
    path = root / "pilot" / "config_freeze.json"
    if not path.is_file():
        raise FileNotFoundError(f"Pilot config freeze missing: {path}")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    data = dict(frozen.get("config") or {})
    data["model"] = model
    if base_url is not None:
        # Explicit loopback endpoint override for a parallel repeat worker.
        # Only the transport endpoint changes; run_heldout_repeats verifies
        # every other frozen config field against the root freeze.
        data["base_url"] = base_url
    allowed = {
        "model",
        "base_url",
        "temperature",
        "seed",
        "max_output_tokens",
        "num_ctx",
        "num_thread",
        "num_batch",
        "timeout_seconds",
        "max_retries",
        "schema_mode",
    }
    return LocalModelConfig(**{key: value for key, value in data.items() if key in allowed})


def _latest_root() -> Path:
    candidates = sorted(
        path
        for path in LIST_ROOT.glob("arm-e-*")
        if path.is_dir() and (path / "freeze.json").is_file()
    )
    if not candidates:
        raise FileNotFoundError("No arm-e-* run root with freeze.json found")
    return candidates[-1]


def _timestamp_root() -> Path:
    from datetime import UTC, datetime

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    root = LIST_ROOT / f"arm-e-{stamp}"
    suffix = 1
    while root.exists():
        root = LIST_ROOT / f"arm-e-{stamp}-{suffix}"
        suffix += 1
    return root


def _local_only_settings():
    # Keep secrets out of this runner entirely.  Settings still resolves the
    # local corpus/DB paths; only the in-memory copy used here is cleared.
    return reload_settings().model_copy(
        update={"openrouter_api_key": "", "live_cloud_enabled": False}
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--root", default=None, help="artifacts root (default: new arm-e-<timestamp>)")
    parser.add_argument("--resume", action="store_true", help="resume the latest (or --root) arm-e-* run")
    parser.add_argument("--pilot-models", default=None, help="comma-separated local models for the dev pilot")
    parser.add_argument(
        "--pilot",
        action="store_true",
        help="run the 12-task dev pilot (default models if --pilot-models is omitted)",
    )
    parser.add_argument("--repeats", type=int, default=None, help="held-out full 120-task repeats")
    parser.add_argument(
        "--repeat-index",
        type=int,
        default=None,
        help="run only this repeat index (1-based) so repeats can run in parallel on separate Ollama ports",
    )
    parser.add_argument(
        "--allow-endpoint-variation",
        action="store_true",
        help="allow only the loopback base_url to differ from the root freeze for a parallel repeat",
    )
    parser.add_argument("--heldout", action="store_true", help="run held-out repeats (requires dev selection)")
    parser.add_argument("--assemble-evidence", action="store_true", help="assemble rc.4 evidence after completion")
    parser.add_argument("--no-evidence", action="store_true", help="do not auto-assemble evidence")
    parser.add_argument("--evidence-root", default=str(EVIDENCE_ROOT))
    parser.add_argument(
        "--import-reference-pilot-root",
        default=None,
        help="copy a completed reference dev pilot (7B) from this isolated root into --root without changing selection",
    )
    parser.add_argument(
        "--local-base-url",
        default=None,
        help="loopback Ollama URL (default: 127.0.0.1:11434 for a new pilot; "
        "frozen endpoint for resumes unless explicitly overridden)",
    )
    parser.add_argument("--max-output-tokens", type=int, default=256)
    parser.add_argument("--num-ctx", type=int, default=2048)
    parser.add_argument("--num-thread", type=int, default=4)
    parser.add_argument("--num-batch", type=int, default=384)
    parser.add_argument("--timeout-seconds", type=float, default=600.0)
    parser.add_argument("--max-retries", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--schema-mode", choices=["strict", "contract"], default="strict")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = _local_only_settings()
    corpus = load_corpus(settings)
    pilot_requested = args.pilot or args.pilot_models is not None
    heldout_requested = (
        args.heldout or args.repeats is not None or args.repeat_index is not None
    )
    reference_import_requested = args.import_reference_pilot_root is not None
    if not (
        pilot_requested
        or heldout_requested
        or args.assemble_evidence
        or reference_import_requested
    ):
        # Default to the complete flow.
        pilot_requested = True
        heldout_requested = True
    if args.resume:
        root = Path(args.root) if args.root else _latest_root()
    else:
        root = Path(args.root) if args.root else _timestamp_root()
    if not args.resume and root.exists() and any(root.iterdir()):
        print(
            f"refusing to mix into existing root {root}; use --resume to continue it",
            file=sys.stderr,
        )
        return 2
    root.mkdir(parents=True, exist_ok=True)
    if args.import_reference_pilot_root:
        reference_report = import_reference_pilot(
            Path(args.import_reference_pilot_root), root
        )
        print(
            f"[arm-e] imported reference pilot model={reference_report.get('model')} "
            f"task_ids_unchanged=True",
            file=sys.stderr,
        )
    config = LocalModelConfig(
        base_url=args.local_base_url or "http://127.0.0.1:11434",
        max_output_tokens=args.max_output_tokens,
        num_ctx=args.num_ctx,
        num_thread=args.num_thread,
        num_batch=args.num_batch,
        timeout_seconds=args.timeout_seconds,
        max_retries=args.max_retries,
        seed=args.seed,
        temperature=args.temperature,
        schema_mode=args.schema_mode,
    )
    try:
        if pilot_requested:
            models = _csv(args.pilot_models) if args.pilot_models else PILOT_MODELS
            print(
                f"[arm-e] dev pilot models={list(models)} tasks={DEV_PILOT_TASKS} root={root}",
                file=sys.stderr,
            )
            pilot = run_dev_pilot(
                settings,
                corpus,
                config,
                root=root,
                models=models,
                resume=args.resume or args.pilot,
            )
            print(
                f"[arm-e] dev selection={pilot['selection'].get('selected')} "
                f"status={pilot['selection'].get('status')}",
                file=sys.stderr,
            )
        selection = read_model_selection(root)
        selected = selection.get("selected")
        if not selected:
            raise RuntimeError("No model selected on dev; refusing held-out run")
        # The held-out config must be the same frozen non-model config used in
        # the dev pilot; only the model name changes after selection.
        config = _config_from_freeze(root, str(selected), args.local_base_url)
        if heldout_requested:
            repeats = args.repeats if args.repeats is not None else REQUIRED_REPEATS
            print(
                f"[arm-e] held-out model={selected} repeats={repeats} "
                f"threads={config.num_thread} ctx={config.num_ctx} root={root} "
                f"base_url={config.base_url} repeat_index={args.repeat_index}",
                file=sys.stderr,
            )

            def progress(kind: str, model: str, task_id: str, record: dict[str, Any]) -> None:
                if record.get("failure"):
                    print(
                        f"[arm-e] {kind} {model} {task_id} FAILED {record.get('failure_code')}",
                        file=sys.stderr,
                    )

            summary = run_heldout_repeats(
                settings,
                corpus,
                config,
                root=root,
                repeats=repeats,
                resume=args.resume or args.heldout,
                progress=progress,
                repeat_indices=(args.repeat_index,)
                if args.repeat_index is not None
                else None,
                allow_endpoint_variation=args.allow_endpoint_variation,
            )
            print(
                f"[arm-e] held-out completed repeats={summary.get('repeats_completed')}/"
                f"{summary.get('repeats_required')} coverage={summary.get('coverage')} "
                f"utility={summary.get('utility_mean')}",
                file=sys.stderr,
            )
        if args.assemble_evidence:
            manifest = write_evidence(
                settings,
                root=root,
                evidence_root=Path(args.evidence_root),
                model=str(selected),
                base_url=config.base_url,
            )
            print(f"[arm-e] evidence={manifest.get('summary')}", file=sys.stderr)
        print(
            json.dumps(
                {
                    "root": str(root),
                    "selected_model": selected,
                    "selected_model_digest": selection.get("selected_digest"),
                    "summary_path": str(root / "arm_e_summary.json"),
                },
                indent=2,
            )
        )
        return 0
    except Exception as exc:  # noqa: BLE001 - concise operator-facing failure
        print(f"arm-e failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
