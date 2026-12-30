"""Load, validate, and hot-reload servers.json configuration."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

VALID_PROBES = frozenset({"auto", "icmp", "tcp"})
DEFAULT_SERVERS_PATH = Path(__file__).resolve().parent.parent / "servers.json"


@dataclass(frozen=True)
class ServerConfig:
    id: str
    game_id: str
    game_name: str
    name: str
    region: str
    host: str
    tcp_port: int = 443
    probe: str = "auto"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_servers(path: Path | str = DEFAULT_SERVERS_PATH) -> dict[str, Any]:
    """Load and validate servers.json, returning grouped games and flat servers."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Server configuration not found: {file_path}")

    with file_path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    if not isinstance(raw, dict):
        raise ValueError("servers.json root must be a JSON object")

    raw_games = raw.get("games")
    if not isinstance(raw_games, list) or not raw_games:
        raise ValueError("servers.json must contain a non-empty 'games' list")

    seen_game_ids: set[str] = set()
    seen_server_ids: set[str] = set()
    games: list[dict[str, Any]] = []
    flat_servers: list[ServerConfig] = []

    for g_idx, game in enumerate(raw_games):
        if not isinstance(game, dict):
            raise ValueError(f"Game entry at index {g_idx} must be an object")

        game_id = str(game.get("id", "")).strip()
        game_name = str(game.get("name", "")).strip()
        if not game_id or not game_name:
            raise ValueError(f"Game entry at index {g_idx} requires non-empty 'id' and 'name'")
        if game_id in seen_game_ids:
            raise ValueError(f"Duplicate game id: {game_id!r}")
        seen_game_ids.add(game_id)

        raw_servers = game.get("servers")
        if not isinstance(raw_servers, list) or not raw_servers:
            raise ValueError(f"Game {game_id!r} must contain a non-empty 'servers' list")

        game_servers: list[dict[str, Any]] = []
        for s_idx, srv in enumerate(raw_servers):
            if not isinstance(srv, dict):
                raise ValueError(f"Server {s_idx} in game {game_id!r} must be an object")

            srv_id = str(srv.get("id", "")).strip()
            srv_name = str(srv.get("name", "")).strip()
            region = str(srv.get("region", "")).strip()
            host = str(srv.get("host", "")).strip()
            probe = str(srv.get("probe", "auto")).strip().lower()
            tcp_port = srv.get("tcp_port", 443)

            if not srv_id or not srv_name or not host:
                raise ValueError(
                    f"Server {s_idx} in game {game_id!r} requires non-empty 'id', 'name', and 'host'"
                )
            if srv_id in seen_server_ids:
                raise ValueError(f"Duplicate server id: {srv_id!r}")
            if probe not in VALID_PROBES:
                raise ValueError(
                    f"Invalid probe mode {probe!r} for server {srv_id!r}; expected one of {sorted(VALID_PROBES)}"
                )
            if not isinstance(tcp_port, int) or isinstance(tcp_port, bool) or not (1 <= tcp_port <= 65535):
                raise ValueError(
                    f"Invalid tcp_port {tcp_port!r} for server {srv_id!r}; expected integer 1..65535"
                )

            seen_server_ids.add(srv_id)
            cfg = ServerConfig(
                id=srv_id,
                game_id=game_id,
                game_name=game_name,
                name=srv_name,
                region=region or "Global",
                host=host,
                tcp_port=tcp_port,
                probe=probe,
            )
            flat_servers.append(cfg)
            game_servers.append(cfg.to_dict())

        games.append({
            "id": game_id,
            "name": game_name,
            "servers": game_servers,
        })

    return {
        "version": raw.get("version", 1),
        "path": str(file_path),
        "games": games,
        "servers": [s.to_dict() for s in flat_servers],
        "server_count": len(flat_servers),
        "game_count": len(games),
    }
