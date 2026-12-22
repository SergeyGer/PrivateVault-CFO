"""Shared deterministic evaluation helpers (precision/recall/FPR)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def _coerce_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "1", "yes", "positive", "pos"}:
            return True
        if text in {"false", "0", "no", "negative", "neg"}:
            return False
    return None


def _extract_key(item: Any, key: str, aliases: tuple[str, ...]) -> str | None:
    names = (key, *aliases)
    if isinstance(item, str):
        return item
    if isinstance(item, Mapping):
        for name in names:
            value = item.get(name)
            if value is not None:
                return str(value)
        return None
    for name in names:
        value = getattr(item, name, None)
        if value is not None:
            return str(value)
    return None


def _label_bool(item: Any, fields: tuple[str, ...]) -> bool | None:
    if isinstance(item, Mapping):
        for name in fields:
            if name in item:
                coerced = _coerce_bool(item[name])
                if coerced is not None:
                    return coerced
        return None
    for name in fields:
        if hasattr(item, name):
            coerced = _coerce_bool(getattr(item, name))
            if coerced is not None:
                return coerced
    return None


def _parse_label_collection(
    items: Any, key: str, aliases: tuple[str, ...], label_fields: tuple[str, ...]
) -> tuple[set[str], set[str]]:
    positives: set[str] = set()
    negatives: set[str] = set()
    if items is None:
        return positives, negatives
    if isinstance(items, Mapping):
        wrapper_positive = next(
            (items[name] for name in ("positives", "positive", "positive_keys") if name in items), None
        )
        wrapper_negative = next(
            (items[name] for name in ("negatives", "negative", "negative_keys") if name in items), None
        )
        if wrapper_positive is not None or wrapper_negative is not None:
            p, _ = _parse_label_collection(wrapper_positive, key, aliases, label_fields)
            n, _ = _parse_label_collection(wrapper_negative, key, aliases, label_fields)
            return p, n
        if "labels" in items:
            return _parse_label_collection(items["labels"], key, aliases, label_fields)
        for item_key, value in items.items():
            # A mapping entry with structured value may carry an explicit label.
            if isinstance(value, Mapping):
                item = dict(value)
                item.setdefault(key, item_key)
                label = _label_bool(item, label_fields)
                if label is False:
                    negatives.add(str(item_key))
                elif label is True:
                    positives.add(str(item_key))
                continue
            coerced = _coerce_bool(value)
            if coerced is True:
                positives.add(str(item_key))
            elif coerced is False:
                negatives.add(str(item_key))
        return positives, negatives
    if isinstance(items, (str, bytes)):
        return {str(items)}, negatives
    if isinstance(items, Iterable):
        for item in items:
            if isinstance(item, str):
                positives.add(item)
                continue
            label = _label_bool(item, label_fields)
            item_key = _extract_key(item, key, aliases)
            if item_key is None:
                continue
            if label is False:
                negatives.add(item_key)
            else:
                positives.add(item_key)
    return positives, negatives


def binary_metrics(
    predicted_keys: Iterable[str],
    labels: Any,
    *,
    key: str,
    aliases: tuple[str, ...],
    label_fields: tuple[str, ...],
    negative_keys: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Compute precision, recall, FPR and supporting counts.

    ``labels`` may be a mapping ``{key: bool}``, a list of id strings
    (positives), or a list of mappings/objects carrying the key plus one of the
    label fields.  Explicit ``negative_keys`` extend the labelled negative set.
    If no negatives are supplied, FPR is computed from the observed false
    positives (with an implicit true-negative count of zero).
    """
    predicted = {str(k) for k in predicted_keys if k is not None}
    positives, negatives = _parse_label_collection(labels, key, aliases, label_fields)
    if negative_keys is not None:
        negatives.update(str(k) for k in negative_keys)
    negatives -= positives

    tp = len(predicted & positives)
    fp = len(predicted - positives)
    fn = len(positives - predicted)
    tn = len(negatives - predicted) if negatives else 0

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "fpr": fpr,
        "false_positive_rate": fpr,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "support": len(positives),
        "predicted": len(predicted),
    }


def item_status(item: Any) -> str | None:
    if isinstance(item, Mapping):
        value = item.get("status")
    else:
        value = getattr(item, "status", None)
    return str(value) if value is not None else None
