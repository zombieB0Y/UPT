"""Pure statistical helpers for latency, jitter, packet loss, sorting, and bufferbloat."""

from __future__ import annotations

import statistics
from typing import Any


def _round2(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 2)


def calculate_jitter(samples: list[float]) -> float | None:
    """Mean absolute difference between consecutive successful RTT samples (ms)."""
    if len(samples) < 2:
        return None
    diffs = [abs(b - a) for a, b in zip(samples, samples[1:])]
    return sum(diffs) / len(diffs)


def calculate_ping_stats(samples: list[float | None]) -> dict[str, Any]:
    """Compute sent, received, loss %, min, avg, median, and jitter from RTT samples."""
    sent = len(samples)
    successful = [s for s in samples if s is not None]
    received = len(successful)

    if sent == 0:
        return {
            "sent": 0,
            "received": 0,
            "loss_pct": 0.0,
            "min_ms": None,
            "avg_ms": None,
            "median_ms": None,
            "jitter_ms": None,
        }

    loss_pct = ((sent - received) / sent) * 100.0
    if received == 0:
        return {
            "sent": sent,
            "received": 0,
            "loss_pct": round(loss_pct, 2),
            "min_ms": None,
            "avg_ms": None,
            "median_ms": None,
            "jitter_ms": None,
        }

    min_ms = min(successful)
    avg_ms = sum(successful) / received
    median_ms = statistics.median(successful)
    jitter_ms = calculate_jitter(successful)

    return {
        "sent": sent,
        "received": received,
        "loss_pct": round(loss_pct, 2),
        "min_ms": _round2(min_ms),
        "avg_ms": _round2(avg_ms),
        "median_ms": _round2(median_ms),
        "jitter_ms": _round2(jitter_ms),
    }


def grade_bufferbloat(
    unloaded_median_ms: float | None,
    loaded_down_median_ms: float | None,
    loaded_up_median_ms: float | None,
) -> dict[str, Any]:
    """Assign bufferbloat grade (A+ to F) from worst loaded median latency increase."""
    if unloaded_median_ms is None:
        return {
            "grade": "N/A",
            "down_delta_ms": None,
            "up_delta_ms": None,
            "max_delta_ms": None,
        }

    down_delta = (
        max(0.0, loaded_down_median_ms - unloaded_median_ms)
        if loaded_down_median_ms is not None
        else None
    )
    up_delta = (
        max(0.0, loaded_up_median_ms - unloaded_median_ms)
        if loaded_up_median_ms is not None
        else None
    )

    deltas = [d for d in (down_delta, up_delta) if d is not None]
    if not deltas:
        return {
            "grade": "N/A",
            "down_delta_ms": _round2(down_delta),
            "up_delta_ms": _round2(up_delta),
            "max_delta_ms": None,
        }

    max_delta = max(deltas)
    if max_delta < 5.0:
        grade = "A+"
    elif max_delta < 30.0:
        grade = "A"
    elif max_delta < 60.0:
        grade = "B"
    elif max_delta < 200.0:
        grade = "C"
    elif max_delta < 400.0:
        grade = "D"
    else:
        grade = "F"

    return {
        "grade": grade,
        "down_delta_ms": _round2(down_delta),
        "up_delta_ms": _round2(up_delta),
        "max_delta_ms": _round2(max_delta),
    }


def sort_server_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort server results ascending by avg ping; unreachable servers go last."""
    return sorted(
        results,
        key=lambda r: (
            r.get("avg_ms") is None,
            r.get("avg_ms") if r.get("avg_ms") is not None else float("inf"),
            r.get("loss_pct", 100.0),
            str(r.get("name", "")).lower(),
        ),
    )
