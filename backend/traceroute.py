"""Async Windows tracert runner with locale-independent hop parsing."""

from __future__ import annotations

import asyncio
import locale
import re
import subprocess
from typing import Any, Callable

# Structural hop line pattern: leading hop number (1..99), followed by 3 RTT-or-'*' columns, then remainder.
# Matches regardless of Windows display language (e.g., 'ms', 'мс', 'ミリ秒').
_HOP_LINE_RE = re.compile(
    r"^\s*(\d{1,2})\s+"
    r"(\*|(?:<\s*)?\d+\s*[^\s\d*]+)\s+"
    r"(\*|(?:<\s*)?\d+\s*[^\s\d*]+)\s+"
    r"(\*|(?:<\s*)?\d+\s*[^\s\d*]+)\s+"
    r"(.*)$"
)
_RTT_VALUE_RE = re.compile(r"^(<\s*)?(\d+)")
_IPV4_RE = re.compile(r"\b((?:\d{1,3}\.){3}\d{1,3})\b")
_IPV6_RE = re.compile(r"\b([0-9a-fA-F:]{2,39}:[0-9a-fA-F:]*)\b")


def _parse_rtt_token(token: str) -> tuple[float | None, str]:
    tok = token.strip()
    if tok == "*":
        return None, "*"
    match = _RTT_VALUE_RE.match(tok)
    if not match:
        return None, tok
    is_lt = match.group(1) is not None
    num = int(match.group(2))
    if is_lt and num <= 1:
        return 0.5, f"<{num} ms"
    return float(num), f"{num} ms"


def parse_tracert_line(line: str) -> dict[str, Any] | None:
    """Parse a single Windows `tracert -d` output line without relying on English text."""
    stripped = line.strip()
    if not stripped:
        return None

    match = _HOP_LINE_RE.match(stripped)
    if not match:
        return None

    hop_num = int(match.group(1))
    raw_tokens = [match.group(2), match.group(3), match.group(4)]
    remainder = match.group(5).strip()

    rtts_ms: list[float | None] = []
    rtts_display: list[str] = []
    for tok in raw_tokens:
        val, disp = _parse_rtt_token(tok)
        rtts_ms.append(val)
        rtts_display.append(disp)

    ip_match = _IPV4_RE.search(remainder)
    if ip_match:
        ip = ip_match.group(1)
        timed_out = False
    else:
        ipv6_match = _IPV6_RE.search(remainder)
        if ipv6_match and ":" in ipv6_match.group(1):
            ip = ipv6_match.group(1)
            timed_out = False
        elif all(v is None for v in rtts_ms):
            ip = "*"
            timed_out = True
        else:
            ip = remainder or "*"
            timed_out = False

    valid_rtts = [v for v in rtts_ms if v is not None]
    avg_ms = round(sum(valid_rtts) / len(valid_rtts), 2) if valid_rtts else None

    return {
        "hop": hop_num,
        "ip": ip,
        "rtts_ms": rtts_ms,
        "rtts_display": rtts_display,
        "avg_ms": avg_ms,
        "timed_out": timed_out,
    }


async def run_traceroute(
    target: str,
    max_hops: int = 20,
    timeout_ms: int = 1000,
    cancel_event: asyncio.Event | None = None,
    on_hop: Callable[[dict[str, Any]], Any] | None = None,
) -> list[dict[str, Any]]:
    """Run Windows `tracert -d` without a console popup and stream parsed hops."""
    hops: list[dict[str, Any]] = []
    encoding = locale.getpreferredencoding(False) or "utf-8"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = await asyncio.create_subprocess_exec(
        "tracert",
        "-d",
        "-h",
        str(max_hops),
        "-w",
        str(timeout_ms),
        target,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        creationflags=creationflags,
    )

    try:
        assert proc.stdout is not None
        while True:
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                break

            try:
                raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=0.3)
            except asyncio.TimeoutError:
                if proc.returncode is not None:
                    break
                continue

            if not raw_line:
                break

            text = raw_line.decode(encoding, errors="replace")
            hop = parse_tracert_line(text)
            if hop is not None:
                hops.append(hop)
                if on_hop is not None:
                    on_hop(hop)

        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
    except asyncio.CancelledError:
        if proc.returncode is None:
            proc.terminate()
            await proc.wait()
        raise

    return hops
