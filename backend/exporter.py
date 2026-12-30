"""Build JSON/CSV diagnostic reports and copy to the Windows clipboard."""

from __future__ import annotations

import csv
import io
import json
import platform
import subprocess
from datetime import datetime, timezone
from typing import Any

from backend.stats import sort_server_results


def build_report(
    ping_results: list[dict[str, Any]] | None = None,
    monitor_snapshot: dict[str, Any] | None = None,
    speedtest_result: dict[str, Any] | None = None,
    servers_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble a unified diagnostic report across all modules."""
    sorted_ping = sort_server_results(list(ping_results)) if ping_results else []
    return {
        "app": "UPT Network Diagnostic",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "system": {
            "os": f"{platform.system()} {platform.release()}",
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "servers_count": servers_meta.get("server_count", 0) if servers_meta else len(sorted_ping),
        "game_ping": sorted_ping,
        "continuous_monitor": monitor_snapshot,
        "speed_test": speedtest_result,
    }


def report_to_json(report: dict[str, Any]) -> str:
    """Serialize report to formatted UTF-8 JSON."""
    return json.dumps(report, indent=2, ensure_ascii=False)


def report_to_csv(report: dict[str, Any]) -> str:
    """Serialize report to CSV covering Game Ping rows plus Monitor & Speed Test summaries."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")

    writer.writerow(["UPT Network Diagnostic Report", report.get("generated_at", "")])
    writer.writerow(["System", report.get("system", {}).get("os", "")])
    writer.writerow([])

    writer.writerow(["[Game Ping]"])
    writer.writerow([
        "Game",
        "Region",
        "Server",
        "Host",
        "Resolved IP",
        "Protocol",
        "Min (ms)",
        "Avg (ms)",
        "Median (ms)",
        "Jitter (ms)",
        "Loss (%)",
        "Sent",
        "Received",
    ])
    for row in report.get("game_ping", []):
        writer.writerow([
            row.get("game_name", ""),
            row.get("region", ""),
            row.get("name", ""),
            row.get("host", ""),
            row.get("resolved_ip", "") or "",
            row.get("protocol", ""),
            row.get("min_ms", "") if row.get("min_ms") is not None else "",
            row.get("avg_ms", "") if row.get("avg_ms") is not None else "",
            row.get("median_ms", "") if row.get("median_ms") is not None else "",
            row.get("jitter_ms", "") if row.get("jitter_ms") is not None else "",
            row.get("loss_pct", ""),
            row.get("sent", 0),
            row.get("received", 0),
        ])

    monitor = report.get("continuous_monitor")
    if monitor:
        writer.writerow([])
        writer.writerow(["[Continuous Monitor]"])
        writer.writerow([
            "Label",
            "Host",
            "Resolved IP",
            "Protocol",
            "Interval (ms)",
            "Min (ms)",
            "Avg (ms)",
            "Median (ms)",
            "Jitter (ms)",
            "Loss (%)",
            "Samples",
        ])
        writer.writerow([
            monitor.get("label", ""),
            monitor.get("host", ""),
            monitor.get("resolved_ip", "") or "",
            monitor.get("protocol", "") or "",
            monitor.get("interval_ms", ""),
            monitor.get("min_ms", "") if monitor.get("min_ms") is not None else "",
            monitor.get("avg_ms", "") if monitor.get("avg_ms") is not None else "",
            monitor.get("median_ms", "") if monitor.get("median_ms") is not None else "",
            monitor.get("jitter_ms", "") if monitor.get("jitter_ms") is not None else "",
            monitor.get("loss_pct", ""),
            monitor.get("sent", 0),
        ])

    speed = report.get("speed_test")
    if speed:
        writer.writerow([])
        writer.writerow(["[Speed Test]"])
        writer.writerow([
            "Timestamp",
            "Mode",
            "PoP",
            "Download (Mbps)",
            "Upload (Mbps)",
            "Unloaded Median (ms)",
            "Unloaded Jitter (ms)",
            "Loaded Down Median (ms)",
            "Loaded Up Median (ms)",
            "Bufferbloat Grade",
            "Bufferbloat Max Delta (ms)",
            "Downloaded (bytes)",
            "Uploaded (bytes)",
        ])
        unloaded = speed.get("unloaded", {})
        loaded_down = speed.get("loaded_down", {})
        loaded_up = speed.get("loaded_up", {})
        bloat = speed.get("bufferbloat", {})
        writer.writerow([
            speed.get("timestamp", ""),
            speed.get("mode", ""),
            speed.get("pop", "") or "",
            speed.get("download_mbps", "") if speed.get("download_mbps") is not None else "",
            speed.get("upload_mbps", "") if speed.get("upload_mbps") is not None else "",
            unloaded.get("median_ms", "") if unloaded.get("median_ms") is not None else "",
            unloaded.get("jitter_ms", "") if unloaded.get("jitter_ms") is not None else "",
            loaded_down.get("median_ms", "") if loaded_down.get("median_ms") is not None else "",
            loaded_up.get("median_ms", "") if loaded_up.get("median_ms") is not None else "",
            bloat.get("grade", ""),
            bloat.get("max_delta_ms", "") if bloat.get("max_delta_ms") is not None else "",
            speed.get("bytes_downloaded", 0),
            speed.get("bytes_uploaded", 0),
        ])

    return buf.getvalue()


def copy_text_to_clipboard(text: str) -> bool:
    """Copy text to the Windows clipboard using clip.exe (UTF-16 LE)."""
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["clip"],
            input=text.encode("utf-16-le"),
            check=True,
            creationflags=creationflags,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
