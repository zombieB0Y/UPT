"""Unprivileged Windows ICMP (iphlpapi.dll) + async TCP handshake fallback engine."""

from __future__ import annotations

import asyncio
import ctypes
import ipaddress
import socket
import struct
import time
from collections import deque
from ctypes import wintypes
from datetime import datetime, timezone
from typing import Any, Callable

from backend.config import ServerConfig
from backend.stats import calculate_ping_stats, sort_server_results

IP_SUCCESS = 0
ICMP_PAYLOAD = b"UPT-PING" * 4  # 32 bytes


class IP_OPTION_INFORMATION(ctypes.Structure):
    """Win32 IP_OPTION_INFORMATION with natural C alignment (16 bytes on x64)."""

    _fields_ = [
        ("Ttl", ctypes.c_ubyte),
        ("Tos", ctypes.c_ubyte),
        ("Flags", ctypes.c_ubyte),
        ("OptionsSize", ctypes.c_ubyte),
        ("OptionsData", ctypes.c_void_p),
    ]


class ICMP_ECHO_REPLY(ctypes.Structure):
    """Win32 ICMP_ECHO_REPLY with natural C alignment (40 bytes on x64)."""

    _fields_ = [
        ("Address", ctypes.c_ulong),
        ("Status", ctypes.c_ulong),
        ("RoundTripTime", ctypes.c_ulong),
        ("DataSize", ctypes.c_ushort),
        ("Reserved", ctypes.c_ushort),
        ("Data", ctypes.c_void_p),
        ("Options", IP_OPTION_INFORMATION),
    ]


_iphlpapi: ctypes.WinDLL | None = None
_icmp_available: bool = False

try:
    _iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)
    _iphlpapi.IcmpCreateFile.argtypes = []
    _iphlpapi.IcmpCreateFile.restype = wintypes.HANDLE

    _iphlpapi.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
    _iphlpapi.IcmpCloseHandle.restype = wintypes.BOOL

    _iphlpapi.IcmpSendEcho.argtypes = [
        wintypes.HANDLE,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ushort,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
    ]
    _iphlpapi.IcmpSendEcho.restype = ctypes.c_ulong
    _icmp_available = True
except (OSError, AttributeError):
    _icmp_available = False


def get_icmp_struct_info() -> dict[str, int]:
    """Return ctypes struct sizes and key field offsets for alignment verification."""
    return {
        "ptr_size": ctypes.sizeof(ctypes.c_void_p),
        "ip_option_info_size": ctypes.sizeof(IP_OPTION_INFORMATION),
        "icmp_echo_reply_size": ctypes.sizeof(ICMP_ECHO_REPLY),
        "status_offset": ICMP_ECHO_REPLY.Status.offset,
        "rtt_offset": ICMP_ECHO_REPLY.RoundTripTime.offset,
        "data_offset": ICMP_ECHO_REPLY.Data.offset,
        "options_offset": ICMP_ECHO_REPLY.Options.offset,
    }


def icmp_ping_sync(ip: str, timeout_ms: int = 1500, payload: bytes = ICMP_PAYLOAD) -> tuple[float | None, bool, int | None]:
    """Send a single unprivileged ICMP echo request to an IPv4 address.

    Returns (rtt_ms, success, status_code).
    """
    if not _icmp_available or _iphlpapi is None:
        return None, False, None

    invalid_handle = wintypes.HANDLE(-1).value
    handle = _iphlpapi.IcmpCreateFile()
    if not handle or handle == invalid_handle:
        return None, False, None

    try:
        dest_addr = struct.unpack("I", socket.inet_aton(ip))[0]
        send_buf = ctypes.create_string_buffer(payload, len(payload))
        reply_size = ctypes.sizeof(ICMP_ECHO_REPLY) + len(payload) + 8
        reply_buf = ctypes.create_string_buffer(reply_size)

        t0 = time.perf_counter()
        reply_count = _iphlpapi.IcmpSendEcho(
            handle,
            dest_addr,
            send_buf,
            len(payload),
            None,
            reply_buf,
            reply_size,
            timeout_ms,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        if reply_count == 0:
            return None, False, None

        reply = ICMP_ECHO_REPLY.from_buffer(reply_buf)
        status = int(reply.Status)
        if status != IP_SUCCESS:
            return None, False, status

        return elapsed_ms, True, status
    except OSError:
        return None, False, None
    finally:
        _iphlpapi.IcmpCloseHandle(handle)


async def icmp_ping_once(ip: str, timeout_ms: int = 1500) -> float | None:
    """Async wrapper running native ICMP echo in a worker thread."""
    rtt_ms, ok, _ = await asyncio.to_thread(icmp_ping_sync, ip, timeout_ms)
    return rtt_ms if ok else None


async def tcp_ping_once(ip: str, port: int = 443, timeout_s: float = 1.5) -> float | None:
    """Measure a single TCP handshake RTT against an already-resolved IP."""
    writer = None
    try:
        t0 = time.perf_counter()
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, port),
            timeout=timeout_s,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return elapsed_ms
    except (asyncio.TimeoutError, OSError):
        return None
    finally:
        if writer is not None:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except (asyncio.TimeoutError, OSError):
                pass


async def resolve_host(host: str, retries: int = 2) -> str:
    """Pre-resolve a hostname to an IPv4 string once before timed probes."""
    cleaned = host.strip()
    try:
        ipaddress.IPv4Address(cleaned)
        return cleaned
    except ipaddress.AddressValueError:
        pass

    loop = asyncio.get_running_loop()
    last_exc: OSError | None = None
    for attempt in range(retries + 1):
        try:
            infos = await loop.getaddrinfo(
                cleaned,
                None,
                family=socket.AF_INET,
                type=socket.SOCK_STREAM,
            )
            if infos:
                return str(infos[0][4][0])
            raise socket.gaierror(f"Could not resolve IPv4 address for {cleaned!r}")
        except OSError as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(0.15 * (attempt + 1))

    assert last_exc is not None
    raise last_exc


async def _detect_protocol_and_first_sample(
    ip: str,
    port: int,
    probe_mode: str,
    timeout_ms: int = 1500,
) -> tuple[str, float | None]:
    """Select ICMP or TCP for the run and return the first sample without extra delay."""
    timeout_s = timeout_ms / 1000.0
    if probe_mode == "tcp":
        rtt = await tcp_ping_once(ip, port, timeout_s=timeout_s)
        return "TCP", rtt

    if probe_mode == "icmp":
        rtt = await icmp_ping_once(ip, timeout_ms=timeout_ms)
        return "ICMP", rtt

    # auto mode: prefer ICMP, fall back to TCP handshake if ICMP fails
    icmp_rtt = await icmp_ping_once(ip, timeout_ms=timeout_ms)
    if icmp_rtt is not None:
        return "ICMP", icmp_rtt

    tcp_rtt = await tcp_ping_once(ip, port, timeout_s=timeout_s)
    if tcp_rtt is not None:
        return "TCP", tcp_rtt

    return "ICMP", None


async def probe_server(
    server: ServerConfig | dict[str, Any],
    probes: int = 6,
    interval_ms: int = 150,
    timeout_ms: int = 1500,
    cancel_event: asyncio.Event | None = None,
) -> dict[str, Any]:
    """Probe a single server: pre-resolve DNS once, then run timed probes."""
    if isinstance(server, ServerConfig):
        meta = server.to_dict()
    else:
        meta = dict(server)

    host = str(meta["host"])
    tcp_port = int(meta.get("tcp_port", 443))
    probe_mode = str(meta.get("probe", "auto")).lower()

    base_result: dict[str, Any] = {
        **meta,
        "resolved_ip": None,
        "protocol": "ICMP" if probe_mode != "tcp" else "TCP",
        "samples_ms": [],
        "error": None,
        **calculate_ping_stats([]),
    }

    try:
        resolved_ip = await resolve_host(host)
    except OSError as exc:
        base_result["error"] = f"DNS failed: {exc}"
        base_result["sent"] = probes
        base_result["received"] = 0
        base_result["loss_pct"] = 100.0
        return base_result

    base_result["resolved_ip"] = resolved_ip
    samples: list[float | None] = []
    protocol = "ICMP"

    if cancel_event and cancel_event.is_set():
        return base_result

    # First probe also chooses the protocol in auto mode
    protocol, first_rtt = await _detect_protocol_and_first_sample(
        resolved_ip,
        tcp_port,
        probe_mode,
        timeout_ms=timeout_ms,
    )
    samples.append(first_rtt)
    timeout_s = timeout_ms / 1000.0

    for _ in range(1, max(1, probes)):
        if cancel_event and cancel_event.is_set():
            break
        await asyncio.sleep(interval_ms / 1000.0)
        if cancel_event and cancel_event.is_set():
            break
        if protocol == "TCP":
            rtt = await tcp_ping_once(resolved_ip, tcp_port, timeout_s=timeout_s)
        else:
            rtt = await icmp_ping_once(resolved_ip, timeout_ms=timeout_ms)
        samples.append(rtt)

    stats = calculate_ping_stats(samples)
    base_result.update(stats)
    base_result["protocol"] = protocol
    base_result["samples_ms"] = [round(s, 2) if s is not None else None for s in samples]
    if stats["received"] == 0:
        base_result["error"] = "Unreachable"
    return base_result


async def run_batch_ping(
    servers: list[ServerConfig | dict[str, Any]],
    probes: int = 6,
    concurrency: int = 16,
    interval_ms: int = 150,
    timeout_ms: int = 1500,
    cancel_event: asyncio.Event | None = None,
    on_result: Callable[[dict[str, Any], int, int], Any] | None = None,
) -> list[dict[str, Any]]:
    """Run bounded concurrent ping probes across a list of servers."""
    sem = asyncio.Semaphore(max(1, concurrency))
    total = len(servers)
    completed = 0
    results: list[dict[str, Any]] = []
    lock = asyncio.Lock()

    async def _worker(srv: ServerConfig | dict[str, Any]) -> None:
        nonlocal completed
        if cancel_event and cancel_event.is_set():
            return
        async with sem:
            if cancel_event and cancel_event.is_set():
                return
            res = await probe_server(
                srv,
                probes=probes,
                interval_ms=interval_ms,
                timeout_ms=timeout_ms,
                cancel_event=cancel_event,
            )
        async with lock:
            completed += 1
            results.append(res)
            current_completed = completed
        if on_result is not None:
            on_result(res, current_completed, total)

    tasks = [asyncio.create_task(_worker(s)) for s in servers]
    await asyncio.gather(*tasks, return_exceptions=False)
    return sort_server_results(results)


async def run_continuous_monitor(
    target: dict[str, Any],
    interval_ms: int = 1000,
    timeout_ms: int = 1500,
    max_history: int = 120,
    cancel_event: asyncio.Event | None = None,
    on_sample: Callable[[dict[str, Any]], Any] | None = None,
) -> dict[str, Any]:
    """Continuously probe a single target, emitting live samples and rolling stats."""
    host = str(target.get("host", "")).strip()
    label = str(target.get("name") or host).strip()
    tcp_port = int(target.get("tcp_port", 443))
    probe_mode = str(target.get("probe", "auto")).lower()
    interval_s = max(0.25, interval_ms / 1000.0)
    timeout_s = timeout_ms / 1000.0

    snapshot: dict[str, Any] = {
        "label": label,
        "host": host,
        "tcp_port": tcp_port,
        "resolved_ip": None,
        "protocol": None,
        "interval_ms": interval_ms,
        "samples": [],
        "error": None,
        **calculate_ping_stats([]),
    }

    try:
        resolved_ip = await resolve_host(host)
    except OSError as exc:
        snapshot["error"] = f"DNS failed: {exc}"
        if on_sample is not None:
            on_sample({"type": "error", **snapshot})
        return snapshot

    snapshot["resolved_ip"] = resolved_ip
    history: deque[float | None] = deque(maxlen=max_history)
    sample_records: deque[dict[str, Any]] = deque(maxlen=max_history)
    protocol: str | None = None
    seq = 0

    while cancel_event is None or not cancel_event.is_set():
        tick_start = time.monotonic()
        seq += 1

        if protocol is None:
            protocol, rtt = await _detect_protocol_and_first_sample(
                resolved_ip,
                tcp_port,
                probe_mode,
                timeout_ms=timeout_ms,
            )
        elif protocol == "TCP":
            rtt = await tcp_ping_once(resolved_ip, tcp_port, timeout_s=timeout_s)
        else:
            rtt = await icmp_ping_once(resolved_ip, timeout_ms=timeout_ms)

        history.append(rtt)
        rounded_rtt = round(rtt, 2) if rtt is not None else None
        stats = calculate_ping_stats(list(history))
        ts = datetime.now(timezone.utc).isoformat()

        record = {
            "seq": seq,
            "timestamp": ts,
            "rtt_ms": rounded_rtt,
            "protocol": protocol,
            "resolved_ip": resolved_ip,
        }
        sample_records.append(record)

        snapshot.update({
            "protocol": protocol,
            "samples": list(sample_records),
            **stats,
        })

        if on_sample is not None:
            on_sample({
                "type": "sample",
                "label": label,
                "host": host,
                "resolved_ip": resolved_ip,
                "protocol": protocol,
                "seq": seq,
                "timestamp": ts,
                "rtt_ms": rounded_rtt,
                "stats": stats,
            })

        elapsed = time.monotonic() - tick_start
        sleep_for = max(0.05, interval_s - elapsed)
        if cancel_event is not None:
            try:
                await asyncio.wait_for(cancel_event.wait(), timeout=sleep_for)
                break
            except asyncio.TimeoutError:
                pass
        else:
            await asyncio.sleep(sleep_for)

    return snapshot
