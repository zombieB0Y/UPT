"""Manual live smoke test script for UPT backend.

Run directly with:
    .\\.venv\\Scripts\\python.exe tests\\smoke_test.py

Kept without `test_*` function prefixes so pytest only runs fast unit tests.
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import load_servers
from backend.ping_engine import get_icmp_struct_info, icmp_ping_sync, run_batch_ping
from backend.speedtest import run_speedtest
from backend.traceroute import run_traceroute


def check_icmp():
    info = get_icmp_struct_info()
    print("STRUCT_INFO:", info)
    assert info["ptr_size"] == 8
    assert info["ip_option_info_size"] == 16
    assert info["icmp_echo_reply_size"] == 40
    assert info["status_offset"] == 4
    assert info["rtt_offset"] == 8
    assert info["data_offset"] == 16
    assert info["options_offset"] == 24
    print("STRUCT_ALIGNMENT: OK")

    rtt, ok, status = icmp_ping_sync("1.1.1.1", timeout_ms=2000)
    if ok:
        print(f"ICMP 1.1.1.1: ok=True status={status} rtt={rtt:.2f}ms")
    else:
        print(f"ICMP 1.1.1.1: ok=False status={status}")


async def check_servers():
    data = load_servers(ROOT / "servers.json")
    results = await run_batch_ping(
        data["servers"], probes=3, concurrency=16, interval_ms=100, timeout_ms=1500
    )
    print(f"\nLIVE SERVER TEST ({len(results)} servers):")
    print(f"{'GAME':<18} {'REG':<4} {'SERVER':<22} {'PROTO':<5} {'AVG':>8} {'LOSS':>6}  {'IP':<16} HOST")
    print("-" * 118)
    failed = []
    for r in results:
        avg_s = f"{r['avg_ms']:.1f}ms" if r["avg_ms"] is not None else "FAIL"
        ip_s = str(r["resolved_ip"] or "-")
        print(
            f"{r['game_name']:<18} {r['region']:<4} {r['name']:<22} "
            f"{r['protocol']:<5} {avg_s:>8} {r['loss_pct']:>5.0f}%  {ip_s:<16} {r['host']}"
        )
        if r["avg_ms"] is None or r["loss_pct"] == 100:
            failed.append(r)

    print(f"\nFAILED_COUNT: {len(failed)}")
    for f in failed:
        print("  FAIL:", f["id"], f["name"], f["host"], f["error"])


async def check_traceroute():
    print("\nTRACEROUTE 1.1.1.1 (max 5 hops):")
    hops = await run_traceroute("1.1.1.1", max_hops=5, timeout_ms=1000)
    for h in hops:
        print("  HOP", h)


async def check_speedtest():
    print("\nCLOUDFLARE SPEEDTEST (low_data=True):")
    res = await run_speedtest(low_data=True)
    print("  PoP:", res["pop"])
    print("  Download Mbps:", res["download_mbps"], "bytes:", res["bytes_downloaded"])
    print("  Upload Mbps:", res["upload_mbps"], "bytes:", res["bytes_uploaded"])
    print("  Unloaded:", res["unloaded"])
    print("  Loaded Down:", res["loaded_down"])
    print("  Loaded Up:", res["loaded_up"])
    print("  Bufferbloat:", res["bufferbloat"])


async def main():
    check_icmp()
    await check_servers()
    await check_traceroute()
    await check_speedtest()


if __name__ == "__main__":
    asyncio.run(main())
