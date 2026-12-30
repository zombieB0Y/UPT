"""Unit tests for backend/exporter.py."""

import csv
import io
import json

from backend.exporter import build_report, report_to_csv, report_to_json


def _sample_report():
    ping_results = [
        {
            "game_name": "Valorant",
            "region": "EU",
            "name": "Paris",
            "host": "dynamodb.eu-west-3.amazonaws.com",
            "resolved_ip": "52.94.15.1",
            "protocol": "ICMP",
            "min_ms": 28.0,
            "avg_ms": 30.0,
            "median_ms": 29.5,
            "jitter_ms": 1.2,
            "loss_pct": 0.0,
            "sent": 6,
            "received": 6,
        },
        {
            "game_name": "Valorant",
            "region": "EU",
            "name": "Frankfurt",
            "host": "dynamodb.eu-central-1.amazonaws.com",
            "resolved_ip": "52.119.160.1",
            "protocol": "TCP",
            "min_ms": 18.0,
            "avg_ms": 20.0,
            "median_ms": 20.0,
            "jitter_ms": 0.8,
            "loss_pct": 0.0,
            "sent": 6,
            "received": 6,
        },
    ]
    monitor = {
        "label": "Frankfurt",
        "host": "dynamodb.eu-central-1.amazonaws.com",
        "resolved_ip": "52.119.160.1",
        "protocol": "ICMP",
        "interval_ms": 1000,
        "min_ms": 19.0,
        "avg_ms": 21.0,
        "median_ms": 20.5,
        "jitter_ms": 1.1,
        "loss_pct": 0.0,
        "sent": 10,
    }
    speed = {
        "timestamp": "2026-12-30T18:00:00+00:00",
        "mode": "low_data",
        "pop": "CDG",
        "download_mbps": 120.5,
        "upload_mbps": 45.2,
        "bytes_downloaded": 8_000_000,
        "bytes_uploaded": 2_000_000,
        "unloaded": {"median_ms": 18.0, "jitter_ms": 1.4},
        "loaded_down": {"median_ms": 25.0},
        "loaded_up": {"median_ms": 30.0},
        "bufferbloat": {"grade": "A", "max_delta_ms": 12.0},
    }
    return build_report(ping_results, monitor, speed, {"server_count": 46})


def test_report_to_json_is_valid_and_sorted():
    report = _sample_report()
    parsed = json.loads(report_to_json(report))
    assert parsed["servers_count"] == 46
    assert [r["name"] for r in parsed["game_ping"]] == ["Frankfurt", "Paris"]
    assert parsed["speed_test"]["bufferbloat"]["grade"] == "A"


def test_report_to_csv_contains_all_sections():
    csv_text = report_to_csv(_sample_report())
    rows = list(csv.reader(io.StringIO(csv_text)))
    flat = [cell for row in rows for cell in row]
    assert "[Game Ping]" in flat
    assert "[Continuous Monitor]" in flat
    assert "[Speed Test]" in flat
    assert "CDG" in flat
    # Frankfurt must precede Paris (sorted by lowest avg ping)
    assert csv_text.index("Frankfurt") < csv_text.index("Paris")
