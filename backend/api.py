"""PyWebView JS API bridge backed by a dedicated asyncio event loop thread."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import webview

from backend.config import DEFAULT_SERVERS_PATH, load_servers
from backend.exporter import build_report, copy_text_to_clipboard, report_to_csv, report_to_json
from backend.ping_engine import probe_server, resolve_host, run_batch_ping, run_continuous_monitor
from backend.speedtest import run_speedtest
from backend.stats import sort_server_results
from backend.traceroute import run_traceroute


class UptApi:
    """Public methods are exposed to JavaScript via `window.pywebview.api`.

    All internal attributes are underscore-prefixed so PyWebView never attempts
    to serialize handles, loops, or threads into JS.
    """

    def __init__(self, servers_path: Path | str = DEFAULT_SERVERS_PATH) -> None:
        self._window: Any = None
        self._servers_path = Path(servers_path)
        self._servers_data: dict[str, Any] = load_servers(self._servers_path)

        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="upt-asyncio", daemon=True)
        self._thread.start()

        self._cancel_events: dict[str, asyncio.Event] = {}
        self._latest_ping: list[dict[str, Any]] = []
        self._latest_monitor: dict[str, Any] | None = None
        self._latest_speedtest: dict[str, Any] | None = None

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _attach_window(self, window: Any) -> None:
        self._window = window

    def _shutdown(self) -> None:
        for evt in list(self._cancel_events.values()):
            self._loop.call_soon_threadsafe(evt.set)
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)

    def _emit_event(self, event_name: str, payload: Any) -> None:
        if self._window is None:
            return
        try:
            encoded = json.dumps(payload, ensure_ascii=False)
            self._window.evaluate_js(f"window.__uptEvent && window.__uptEvent({event_name!r}, {encoded});")
        except Exception:
            pass

    def _new_cancel_event(self, key: str) -> asyncio.Event:
        old = self._cancel_events.get(key)
        if old is not None:
            self._loop.call_soon_threadsafe(old.set)
        new_evt = asyncio.Event()
        self._cancel_events[key] = new_evt
        return new_evt

    def _cancel_key(self, key: str) -> None:
        evt = self._cancel_events.get(key)
        if evt is not None:
            self._loop.call_soon_threadsafe(evt.set)

    # ---------- Config ----------

    def get_servers(self) -> dict[str, Any]:
        return self._servers_data

    def reload_servers(self) -> dict[str, Any]:
        try:
            self._servers_data = load_servers(self._servers_path)
            return {"ok": True, "data": self._servers_data}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ---------- Game Ping ----------

    def start_ping_test(self, server_ids: list[str] | None = None, probes: int = 6) -> dict[str, Any]:
        cancel_event = self._new_cancel_event("ping")
        probes_clamped = max(1, min(20, int(probes)))
        all_servers = self._servers_data.get("servers", [])
        if server_ids:
            id_set = set(server_ids)
            targets = [s for s in all_servers if s["id"] in id_set]
        else:
            targets = list(all_servers)

        if not targets:
            return {"ok": False, "error": "No servers selected."}

        async def _runner() -> None:
            accum: list[dict[str, Any]] = []

            def _on_result(res: dict[str, Any], done: int, total: int) -> None:
                accum.append(res)
                self._latest_ping = sort_server_results(accum)
                self._emit_event("ping:progress", {
                    "result": res,
                    "completed": done,
                    "total": total,
                    "sorted_results": self._latest_ping,
                })

            final_sorted = await run_batch_ping(
                targets,
                probes=probes_clamped,
                concurrency=16,
                interval_ms=150,
                timeout_ms=1500,
                cancel_event=cancel_event,
                on_result=_on_result,
            )
            self._latest_ping = final_sorted
            self._emit_event("ping:done", {
                "cancelled": cancel_event.is_set(),
                "results": final_sorted,
            })

        asyncio.run_coroutine_threadsafe(_runner(), self._loop)
        return {"ok": True, "total": len(targets), "probes": probes_clamped}

    def stop_ping_test(self) -> dict[str, Any]:
        self._cancel_key("ping")
        return {"ok": True}

    def ping_single_server(self, server_id: str, probes: int = 6) -> dict[str, Any]:
        all_servers = self._servers_data.get("servers", [])
        target = next((s for s in all_servers if s["id"] == server_id), None)
        if target is None:
            return {"ok": False, "error": f"Unknown server id: {server_id}"}

        probes_clamped = max(1, min(20, int(probes)))

        async def _runner() -> None:
            res = await probe_server(
                target,
                probes=probes_clamped,
                interval_ms=150,
                timeout_ms=1500,
            )
            merged = [r for r in self._latest_ping if r.get("id") != server_id]
            merged.append(res)
            self._latest_ping = sort_server_results(merged)
            self._emit_event("ping:single_done", {"result": res})

        asyncio.run_coroutine_threadsafe(_runner(), self._loop)
        return {"ok": True, "server_id": server_id, "probes": probes_clamped}

    # ---------- Continuous Monitor ----------

    def start_monitor(self, target: dict[str, Any], interval_ms: int = 1000) -> dict[str, Any]:
        host = str(target.get("host", "")).strip()
        if not host:
            return {"ok": False, "error": "Please enter a valid host or IP address."}

        cancel_event = self._new_cancel_event("monitor")
        interval_clamped = max(250, min(5000, int(interval_ms)))

        async def _runner() -> None:
            def _on_sample(payload: dict[str, Any]) -> None:
                self._emit_event("monitor:sample", payload)

            snapshot = await run_continuous_monitor(
                target=target,
                interval_ms=interval_clamped,
                timeout_ms=1500,
                max_history=120,
                cancel_event=cancel_event,
                on_sample=_on_sample,
            )
            self._latest_monitor = snapshot
            self._emit_event("monitor:stopped", snapshot)

        asyncio.run_coroutine_threadsafe(_runner(), self._loop)
        return {"ok": True}

    def stop_monitor(self) -> dict[str, Any]:
        self._cancel_key("monitor")
        return {"ok": True}

    # ---------- Traceroute ----------

    def start_traceroute(self, host: str, label: str = "") -> dict[str, Any]:
        clean_host = str(host).strip()
        if not clean_host:
            return {"ok": False, "error": "Missing traceroute target host."}

        cancel_event = self._new_cancel_event("traceroute")

        async def _runner() -> None:
            target_ip = clean_host
            try:
                target_ip = await resolve_host(clean_host)
            except OSError:
                pass

            self._emit_event("traceroute:start", {
                "host": clean_host,
                "label": label or clean_host,
                "resolved_ip": target_ip,
            })

            def _on_hop(hop: dict[str, Any]) -> None:
                self._emit_event("traceroute:hop", hop)

            hops = await run_traceroute(
                target_ip,
                max_hops=20,
                timeout_ms=1000,
                cancel_event=cancel_event,
                on_hop=_on_hop,
            )
            self._emit_event("traceroute:done", {
                "host": clean_host,
                "resolved_ip": target_ip,
                "cancelled": cancel_event.is_set(),
                "hops": hops,
            })

        asyncio.run_coroutine_threadsafe(_runner(), self._loop)
        return {"ok": True}

    def stop_traceroute(self) -> dict[str, Any]:
        self._cancel_key("traceroute")
        return {"ok": True}

    # ---------- Speed Test ----------

    def start_speedtest(self, low_data: bool = False) -> dict[str, Any]:
        cancel_event = self._new_cancel_event("speedtest")

        async def _runner() -> None:
            def _on_progress(payload: dict[str, Any]) -> None:
                self._emit_event("speedtest:progress", payload)

            try:
                result = await run_speedtest(
                    low_data=bool(low_data),
                    cancel_event=cancel_event,
                    on_progress=_on_progress,
                )
                if not result.get("cancelled"):
                    self._latest_speedtest = result
                self._emit_event("speedtest:done", result)
            except Exception as exc:
                self._emit_event("speedtest:error", {"error": str(exc)})

        asyncio.run_coroutine_threadsafe(_runner(), self._loop)
        return {"ok": True, "low_data": bool(low_data)}

    def stop_speedtest(self) -> dict[str, Any]:
        self._cancel_key("speedtest")
        return {"ok": True}

    # ---------- Reports ----------

    def get_report_text(self, fmt: str = "json") -> dict[str, Any]:
        report = build_report(
            ping_results=self._latest_ping,
            monitor_snapshot=self._latest_monitor,
            speedtest_result=self._latest_speedtest,
            servers_meta=self._servers_data,
        )
        fmt_lower = fmt.strip().lower()
        if fmt_lower == "csv":
            return {"ok": True, "format": "csv", "text": report_to_csv(report)}
        return {"ok": True, "format": "json", "text": report_to_json(report)}

    def copy_report(self, fmt: str = "json") -> dict[str, Any]:
        res = self.get_report_text(fmt)
        text = res["text"]
        copied = copy_text_to_clipboard(text)
        return {"ok": copied, "format": res["format"], "error": None if copied else "Clipboard copy failed."}

    def export_report(self, fmt: str = "json") -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Window is not ready."}

        res = self.get_report_text(fmt)
        fmt_lower = res["format"]
        ext = "csv" if fmt_lower == "csv" else "json"
        default_name = f"upt-report-{datetime.now().strftime('%Y%m%d-%H%M%S')}.{ext}"
        file_types = ("CSV files (*.csv)", "All files (*.*)") if ext == "csv" else ("JSON files (*.json)", "All files (*.*)")

        save_dialog_type = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
        selection = self._window.create_file_dialog(
            save_dialog_type,
            save_filename=default_name,
            file_types=file_types,
        )
        if not selection:
            return {"ok": False, "cancelled": True}

        target_path = selection[0] if isinstance(selection, (list, tuple)) else str(selection)
        if not target_path.lower().endswith(f".{ext}"):
            target_path = f"{target_path}.{ext}"

        try:
            Path(target_path).write_text(res["text"], encoding="utf-8")
            return {"ok": True, "path": target_path, "format": fmt_lower}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
