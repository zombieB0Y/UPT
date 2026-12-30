"""Cloudflare speed test module with isolated probe client for bufferbloat accuracy."""

from __future__ import annotations

import asyncio
import random
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from backend.stats import calculate_ping_stats, grade_bufferbloat

DOWN_URL = "https://speed.cloudflare.com/__down"
UP_URL = "https://speed.cloudflare.com/__up"
USER_AGENT = "UPT-NetworkDiagnostic/1.0"


def _meas_id() -> str:
    return f"{random.randint(100000, 999999)}{int(time.time() * 1000)}"


def _extract_pop(headers: httpx.Headers) -> str | None:
    cf_ray = headers.get("cf-ray")
    if cf_ray and "-" in cf_ray:
        return cf_ray.rsplit("-", 1)[-1].strip().upper()
    return None


async def _single_latency_probe(client: httpx.AsyncClient) -> tuple[float | None, str | None]:
    """Measure one HTTP RTT against Cloudflare /__down?bytes=0 on the dedicated probe client."""
    try:
        t0 = time.perf_counter()
        resp = await client.get(
            DOWN_URL,
            params={"bytes": 0, "measId": _meas_id()},
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if resp.status_code != 200:
            return None, None
        return elapsed_ms, _extract_pop(resp.headers)
    except (httpx.HTTPError, OSError):
        return None, None


async def _loaded_probe_loop(
    probe_client: httpx.AsyncClient,
    samples: list[float | None],
    stop_event: asyncio.Event,
    cancel_event: asyncio.Event | None,
    interval_s: float = 0.25,
) -> None:
    """Continuously measure latency on a separate HTTP client during transfer phases."""
    while not stop_event.is_set() and not (cancel_event and cancel_event.is_set()):
        t0 = time.monotonic()
        rtt, _ = await _single_latency_probe(probe_client)
        samples.append(rtt)
        elapsed = time.monotonic() - t0
        sleep_for = max(0.05, interval_s - elapsed)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
        except asyncio.TimeoutError:
            pass


def _calc_mbps(total_bytes: int, elapsed_s: float) -> float:
    if elapsed_s <= 0.0:
        return 0.0
    return (total_bytes * 8.0) / (elapsed_s * 1_000_000.0)


async def _chunked_upload_body(
    total_size: int,
    stop_event: asyncio.Event,
    cancel_event: asyncio.Event | None,
    chunk_size: int = 65536,
):
    """Yield upload bytes in chunks so stalled transfers can abort promptly."""
    block = b"\x55" * chunk_size
    remaining = total_size
    while remaining > 0:
        if stop_event.is_set() or (cancel_event is not None and cancel_event.is_set()):
            return
        send_len = min(chunk_size, remaining)
        yield block if send_len == chunk_size else block[:send_len]
        remaining -= send_len


async def run_speedtest(
    low_data: bool = False,
    cancel_event: asyncio.Event | None = None,
    on_progress: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Run Cloudflare download, upload, unloaded/loaded latency, and bufferbloat test.

    Uses TWO separate httpx.AsyncClient instances so local pool contention never
    distorts loaded-latency (bufferbloat) measurements.
    """
    headers = {"User-Agent": USER_AGENT, "Cache-Control": "no-cache"}
    probe_limits = httpx.Limits(max_connections=4, max_keepalive_connections=4)
    transfer_limits = httpx.Limits(max_connections=16, max_keepalive_connections=16)

    if low_data:
        unloaded_probes = 10
        down_streams = 2
        down_chunk_sizes = [4_000_000]  # 4 MB each -> 8 MB cap across 2 streams
        down_max_bytes = 8_000_000
        down_max_s = 12.0
        up_streams = 2
        up_chunk_sizes = [1_000_000]  # 1 MB each -> 2 MB cap across 2 streams
        up_max_bytes = 2_000_000
        up_max_s = 12.0
        mode = "low_data"
    else:
        unloaded_probes = 16
        down_streams = 4
        down_chunk_sizes = [1_000_000, 5_000_000, 10_000_000]
        down_max_bytes = 80_000_000
        down_max_s = 8.0
        up_streams = 3
        up_chunk_sizes = [512_000, 2_000_000, 4_000_000]
        up_max_bytes = 40_000_000
        up_max_s = 8.0
        mode = "standard"

    def emit(payload: dict[str, Any]) -> None:
        if on_progress is not None:
            on_progress(payload)

    def cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    result: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "pop": None,
        "cancelled": False,
        "download_mbps": None,
        "upload_mbps": None,
        "bytes_downloaded": 0,
        "bytes_uploaded": 0,
        "unloaded": calculate_ping_stats([]),
        "loaded_down": calculate_ping_stats([]),
        "loaded_up": calculate_ping_stats([]),
        "bufferbloat": grade_bufferbloat(None, None, None),
    }

    async with (
        httpx.AsyncClient(headers=headers, limits=probe_limits, timeout=httpx.Timeout(2.5)) as probe_client,
        httpx.AsyncClient(headers=headers, limits=transfer_limits, timeout=httpx.Timeout(20.0)) as transfer_client,
    ):
        # Phase 1: Unloaded latency & PoP discovery
        emit({"phase": "latency", "progress": 0.05, "message": "Warming connection & measuring unloaded latency..."})
        _, pop = await _single_latency_probe(probe_client)
        result["pop"] = pop

        unloaded_samples: list[float | None] = []
        for idx in range(unloaded_probes):
            if cancelled():
                result["cancelled"] = True
                return result
            rtt, maybe_pop = await _single_latency_probe(probe_client)
            if not result["pop"] and maybe_pop:
                result["pop"] = maybe_pop
            unloaded_samples.append(rtt)
            emit({
                "phase": "latency",
                "progress": 0.05 + 0.15 * ((idx + 1) / unloaded_probes),
                "message": f"Unloaded latency probe {idx + 1}/{unloaded_probes}",
                "pop": result["pop"],
                "sample_ms": round(rtt, 2) if rtt is not None else None,
            })

        result["unloaded"] = calculate_ping_stats(unloaded_samples)

        # Phase 2: Download + concurrent loaded latency probes on separate client
        emit({"phase": "download", "progress": 0.22, "message": "Testing download throughput & loaded latency..."})
        down_bytes = 0
        down_lock = asyncio.Lock()
        down_stop = asyncio.Event()
        loaded_down_samples: list[float | None] = []
        down_start = time.monotonic()

        async def _down_worker(worker_idx: int) -> None:
            nonlocal down_bytes
            step = 0
            while not down_stop.is_set() and not cancelled():
                async with down_lock:
                    remaining = down_max_bytes - down_bytes
                    if remaining <= 0:
                        down_stop.set()
                        return
                    chunk_target = down_chunk_sizes[min(step, len(down_chunk_sizes) - 1)]
                    req_bytes = min(chunk_target, remaining)
                step += 1

                try:
                    async with transfer_client.stream(
                        "GET",
                        DOWN_URL,
                        params={"bytes": req_bytes, "measId": f"{_meas_id()}-{worker_idx}"},
                    ) as resp:
                        if resp.status_code != 200:
                            break
                        async for chunk in resp.aiter_bytes(chunk_size=65536):
                            if down_stop.is_set() or cancelled():
                                return
                            async with down_lock:
                                down_bytes += len(chunk)
                                if down_bytes >= down_max_bytes:
                                    down_stop.set()
                                    return
                except (httpx.HTTPError, OSError):
                    break

        async def _down_reporter() -> None:
            while not down_stop.is_set() and not cancelled():
                elapsed = time.monotonic() - down_start
                if elapsed >= down_max_s:
                    down_stop.set()
                    break
                mbps = _calc_mbps(down_bytes, elapsed)
                frac = min(1.0, max(elapsed / down_max_s, down_bytes / max(1, down_max_bytes)))
                emit({
                    "phase": "download",
                    "progress": 0.22 + 0.36 * frac,
                    "mbps": round(mbps, 2),
                    "bytes_downloaded": down_bytes,
                    "loaded_down_ms": calculate_ping_stats(loaded_down_samples)["median_ms"],
                    "message": f"Download: {mbps:.1f} Mbps",
                })
                await asyncio.sleep(0.25)

        probe_task = asyncio.create_task(
            _loaded_probe_loop(probe_client, loaded_down_samples, down_stop, cancel_event)
        )
        reporter_task = asyncio.create_task(_down_reporter())
        workers = [asyncio.create_task(_down_worker(i)) for i in range(down_streams)]
        await asyncio.gather(*workers, return_exceptions=True)
        down_stop.set()
        await asyncio.gather(probe_task, reporter_task, return_exceptions=True)

        down_elapsed = max(0.001, time.monotonic() - down_start)
        result["bytes_downloaded"] = down_bytes
        result["download_mbps"] = round(_calc_mbps(down_bytes, down_elapsed), 2) if down_bytes > 0 else 0.0
        result["loaded_down"] = calculate_ping_stats(loaded_down_samples)

        if cancelled():
            result["cancelled"] = True
            return result

        # Brief settle pause between download and upload
        await asyncio.sleep(0.3)

        # Phase 3: Upload + concurrent loaded latency probes on separate client
        emit({"phase": "upload", "progress": 0.60, "message": "Testing upload throughput & loaded latency..."})
        up_bytes = 0
        up_reserved = 0
        up_lock = asyncio.Lock()
        up_stop = asyncio.Event()
        loaded_up_samples: list[float | None] = []
        up_start = time.monotonic()

        async def _up_worker(worker_idx: int) -> None:
            nonlocal up_bytes, up_reserved
            step = 0
            stalled_retried = False
            while not up_stop.is_set() and not cancelled():
                remaining_phase_s = up_max_s - (time.monotonic() - up_start)
                if remaining_phase_s <= 0.1:
                    up_stop.set()
                    return

                async with up_lock:
                    remaining = up_max_bytes - up_reserved
                    if remaining <= 0:
                        return
                    chunk_target = up_chunk_sizes[min(step, len(up_chunk_sizes) - 1)]
                    if stalled_retried:
                        chunk_target = min(chunk_target, 524_288)
                    req_size = min(chunk_target, remaining)
                    up_reserved += req_size
                step += 1

                req_timeout = httpx.Timeout(connect=4.0, read=5.0, write=5.0, pool=4.0)
                wall_timeout = max(1.5, min(6.0, remaining_phase_s + 0.5))

                try:
                    resp = await asyncio.wait_for(
                        transfer_client.post(
                            UP_URL,
                            params={"measId": f"{_meas_id()}-{worker_idx}"},
                            content=_chunked_upload_body(req_size, up_stop, cancel_event),
                            headers={
                                "Content-Type": "application/octet-stream",
                                "Content-Length": str(req_size),
                            },
                            timeout=req_timeout,
                        ),
                        timeout=wall_timeout,
                    )
                    if resp.status_code not in (200, 204):
                        async with up_lock:
                            up_reserved -= req_size
                        break
                    async with up_lock:
                        up_bytes += req_size
                        if up_bytes >= up_max_bytes:
                            up_stop.set()
                            return
                except (asyncio.TimeoutError, httpx.HTTPError, OSError):
                    async with up_lock:
                        up_reserved -= req_size
                    if up_stop.is_set() or cancelled() or stalled_retried:
                        break
                    stalled_retried = True
                    await asyncio.sleep(0.15)

        async def _up_reporter() -> None:
            while not up_stop.is_set() and not cancelled():
                elapsed = time.monotonic() - up_start
                if elapsed >= up_max_s:
                    up_stop.set()
                    break
                mbps = _calc_mbps(up_bytes, elapsed)
                frac = min(1.0, max(elapsed / up_max_s, up_bytes / max(1, up_max_bytes)))
                emit({
                    "phase": "upload",
                    "progress": 0.60 + 0.36 * frac,
                    "mbps": round(mbps, 2),
                    "bytes_uploaded": up_bytes,
                    "loaded_up_ms": calculate_ping_stats(loaded_up_samples)["median_ms"],
                    "message": f"Upload: {mbps:.1f} Mbps",
                })
                await asyncio.sleep(0.25)

        up_probe_task = asyncio.create_task(
            _loaded_probe_loop(probe_client, loaded_up_samples, up_stop, cancel_event)
        )
        up_reporter_task = asyncio.create_task(_up_reporter())
        up_workers = [asyncio.create_task(_up_worker(i)) for i in range(up_streams)]

        async def _wait_for_upload_end() -> None:
            while not up_stop.is_set() and not cancelled():
                if all(w.done() for w in up_workers):
                    up_stop.set()
                    return
                await asyncio.sleep(0.05)

        await _wait_for_upload_end()
        up_stop.set()
        try:
            await asyncio.wait_for(asyncio.gather(*up_workers, return_exceptions=True), timeout=1.5)
        except asyncio.TimeoutError:
            for w in up_workers:
                if not w.done():
                    w.cancel()
            await asyncio.gather(*up_workers, return_exceptions=True)

        await asyncio.gather(up_probe_task, up_reporter_task, return_exceptions=True)

        up_elapsed = max(0.001, time.monotonic() - up_start)
        result["bytes_uploaded"] = up_bytes
        result["upload_mbps"] = round(_calc_mbps(up_bytes, up_elapsed), 2) if up_bytes > 0 else 0.0
        result["loaded_up"] = calculate_ping_stats(loaded_up_samples)

    if cancelled():
        result["cancelled"] = True
        return result

    result["bufferbloat"] = grade_bufferbloat(
        result["unloaded"].get("median_ms"),
        result["loaded_down"].get("median_ms"),
        result["loaded_up"].get("median_ms"),
    )

    emit({"phase": "done", "progress": 1.0, "message": "Speed test complete", "result": result})
    return result
