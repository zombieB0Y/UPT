"""Unit tests for backend/config.py and servers.json."""

import json

import pytest

from backend.config import DEFAULT_SERVERS_PATH, load_servers


def test_default_servers_json_contains_required_games_and_valorant_eu():
    data = load_servers(DEFAULT_SERVERS_PATH)
    assert data["game_count"] >= 5
    game_ids = {g["id"] for g in data["games"]}
    assert {"valorant", "cs2", "lol", "fortnite", "apex"}.issubset(game_ids)

    valorant = next(g for g in data["games"] if g["id"] == "valorant")
    eu_names = {s["name"].lower() for s in valorant["servers"] if s["region"] == "EU"}
    for city in ("madrid", "paris", "frankfurt", "london", "istanbul"):
        assert any(city in name for name in eu_names), f"Missing Valorant EU city: {city}"

    regions = {s["region"] for s in valorant["servers"]}
    assert {"EU", "NA", "AP"}.issubset(regions)


def test_load_servers_rejects_duplicate_ids(tmp_path):
    bad = tmp_path / "servers.json"
    bad.write_text(
        json.dumps({
            "games": [
                {
                    "id": "g1",
                    "name": "Game 1",
                    "servers": [
                        {"id": "dup", "name": "A", "region": "EU", "host": "1.1.1.1"},
                        {"id": "dup", "name": "B", "region": "EU", "host": "8.8.8.8"},
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate server id"):
        load_servers(bad)


def test_load_servers_rejects_invalid_probe_and_port(tmp_path):
    bad_probe = tmp_path / "bad_probe.json"
    bad_probe.write_text(
        json.dumps({
            "games": [
                {
                    "id": "g1",
                    "name": "Game 1",
                    "servers": [
                        {"id": "s1", "name": "A", "region": "EU", "host": "1.1.1.1", "probe": "udp"},
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid probe mode"):
        load_servers(bad_probe)

    bad_port = tmp_path / "bad_port.json"
    bad_port.write_text(
        json.dumps({
            "games": [
                {
                    "id": "g1",
                    "name": "Game 1",
                    "servers": [
                        {"id": "s1", "name": "A", "region": "EU", "host": "1.1.1.1", "tcp_port": 99999},
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid tcp_port"):
        load_servers(bad_port)
