"""Unit tests for backend/stats.py."""

import pytest

from backend.stats import (
    calculate_jitter,
    calculate_ping_stats,
    grade_bufferbloat,
    sort_server_results,
)


def test_calculate_jitter_mean_abs_consecutive_diff():
    # |20-10| + |15-20| + |25-15| = 10 + 5 + 10 = 25 / 3
    assert calculate_jitter([10.0, 20.0, 15.0, 25.0]) == pytest.approx(25.0 / 3.0)
    assert calculate_jitter([30.0, 30.0, 30.0]) == 0.0
    assert calculate_jitter([12.0]) is None
    assert calculate_jitter([]) is None


def test_calculate_ping_stats_with_loss():
    stats = calculate_ping_stats([10.0, None, 20.0, 40.0])
    assert stats["sent"] == 4
    assert stats["received"] == 3
    assert stats["loss_pct"] == 25.0
    assert stats["min_ms"] == 10.0
    assert stats["avg_ms"] == pytest.approx(23.33, abs=0.01)
    assert stats["median_ms"] == 20.0
    # consecutive successful: [10, 20, 40] -> (10 + 20) / 2 = 15.0
    assert stats["jitter_ms"] == 15.0


def test_calculate_ping_stats_all_lost():
    stats = calculate_ping_stats([None, None, None])
    assert stats["sent"] == 3
    assert stats["received"] == 0
    assert stats["loss_pct"] == 100.0
    assert stats["min_ms"] is None
    assert stats["avg_ms"] is None
    assert stats["median_ms"] is None
    assert stats["jitter_ms"] is None


def test_calculate_ping_stats_empty():
    stats = calculate_ping_stats([])
    assert stats["sent"] == 0
    assert stats["received"] == 0
    assert stats["loss_pct"] == 0.0


@pytest.mark.parametrize(
    ("unloaded", "down", "up", "expected_grade"),
    [
        (20.0, 22.0, 24.5, "A+"),
        (20.0, 25.0, 20.0, "A"),
        (20.0, 49.9, 20.0, "A"),
        (20.0, 50.0, 20.0, "B"),
        (20.0, 79.9, 20.0, "B"),
        (20.0, 80.0, 20.0, "C"),
        (20.0, 219.9, 20.0, "C"),
        (20.0, 220.0, 20.0, "D"),
        (20.0, 419.9, 20.0, "D"),
        (20.0, 420.0, 20.0, "F"),
        (20.0, 18.0, 19.0, "A+"),  # negative delta clamps to 0
        (None, 30.0, 40.0, "N/A"),
    ],
)
def test_grade_bufferbloat_boundaries(unloaded, down, up, expected_grade):
    res = grade_bufferbloat(unloaded, down, up)
    assert res["grade"] == expected_grade


def test_sort_server_results_orders_lowest_first_and_unreachable_last():
    rows = [
        {"name": "Unreachable B", "avg_ms": None, "loss_pct": 100.0},
        {"name": "Paris", "avg_ms": 38.5, "loss_pct": 0.0},
        {"name": "Frankfurt", "avg_ms": 22.1, "loss_pct": 0.0},
        {"name": "Unreachable A", "avg_ms": None, "loss_pct": 100.0},
        {"name": "London", "avg_ms": 38.5, "loss_pct": 0.0},
    ]
    ordered = sort_server_results(rows)
    assert [r["name"] for r in ordered] == [
        "Frankfurt",
        "London",
        "Paris",
        "Unreachable A",
        "Unreachable B",
    ]
