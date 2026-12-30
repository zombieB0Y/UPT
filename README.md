# UPT — Ultimate Ping Test

A fast, open-source Windows 10 & 11 network diagnostic app for gamers — native unprivileged ICMP pings, live latency monitoring, traceroute, and Cloudflare bufferbloat testing.

[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4?logo=windows&logoColor=white)](https://github.com/zombieB0Y/UPT)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyWebView](https://img.shields.io/badge/UI-PyWebView%20%2B%20WebView2-0ea5e9)](https://pywebview.flowrl.com/)
[![Tests: 27 Passing](https://img.shields.io/badge/Tests-27%20Passing-22c55e)](#quick-start-windows-10--11)
[![MIT License](https://img.shields.io/badge/License-MIT-6366f1)](LICENSE)

![UPT Game Ping Tester](docs/screenshots/game-ping.png)

---

## Why Native Instead of a Browser Site?

Browser ping tools run inside a web sandbox, so they cannot send raw or native ICMP echo requests — they have to time **HTTPS requests**, adding TLS/HTTP framing and browser event-loop jitter on top of real network latency.

- **True OS-level latency:** UPT calls Windows' built-in `iphlpapi.dll` (`IcmpSendEcho`) directly for unprivileged ICMP probes (no admin prompt required), with automatic async **TCP handshake fallback** when a host drops ICMP.
- **No DNS skew:** Every target is pre-resolved once before the timed probe loop begins, so DNS lookup time never inflates sample #1 or jitter.
- **Clean bufferbloat measurement:** Download/upload tests hit Cloudflare's `speed.cloudflare.com/__down` and `/__up` endpoints while a **separate, isolated `httpx.AsyncClient`** runs loaded-latency probes — preventing local connection-pool contention, ads, and tab overhead from distorting your grade. Includes a **Quick / Low-Data Mode** (`~8 MB down / 2 MB up`) for metered connections.

### Measured Comparison (Same Connection)

| Region | UPT (Native ICMP) | Browser (HTTPS) | Difference |
| --- | ---: | ---: | ---: |
| Madrid / Spain | `50.5 ms` | `66 ms` | **-15.5 ms** |
| Paris | `65.2 ms` | `81 ms` | **-15.8 ms** |
| Frankfurt | `68.8 ms` | `84 ms` | **-15.2 ms** |

> **Note:** Live game match servers often rotate IPs and block direct ICMP pings. UPT probes stable regional endpoints located in the same cities and cloud zones so you can reliably compare regions, spot jitter, and diagnose routing before queuing.

---

## Features & Screenshots

### Game Ping Tester
- Concurrent async probes across **46 servers / 5 games** (**Valorant** EU/NA/AP, **CS2**, **League of Legends**, **Fortnite**, **Apex Legends**).
- Reports **Min**, **Avg**, **Median**, **Jitter** (mean absolute difference between consecutive successful samples), and **Packet Loss %**.
- Auto-sorts by lowest average ping, persists your last Game/Region filter, displays the filtered target count on **Run Ping Test (N)**, and includes a per-row quick **Ping** button.

### Continuous Monitor
Track any configured server or custom IP/hostname at `500 ms`, `1 s`, or `2 s` intervals with a high-DPI HTML5 `<canvas>` live chart, `40 ms` / `80 ms` threshold guides, red packet-loss markers, hover tooltips, and rolling stats.

![UPT Continuous Monitor](docs/screenshots/continuous-monitor.png)

### Speed Test & Bufferbloat
Measure **download Mbps**, **upload Mbps**, **unloaded vs. loaded latency**, **jitter**, Cloudflare **PoP**, and **bufferbloat grade (`A+`–`F`)** with a live throughput sparkline and **Quick / Low-Data Mode** toggle.

![UPT Speed Test & Bufferbloat](docs/screenshots/speed-test.png)

### Quick Traceroute & Report Export
- **Traceroute Drawer:** Runs `tracert -d` with no console window flash and parses hops using locale-independent RTT/IP/`*` patterns.
- **Copy / Export Report:** One-click **Copy JSON**, **Copy CSV**, **Export JSON**, or **Export CSV** via native Windows Save dialog.

---

## Architecture

```mermaid
flowchart LR
    UI["WebView2 UI (HTML / CSS / Canvas)"] <--> Bridge["PyWebView Bridge (UptApi)"]
    Bridge <--> Loop["Asyncio Engine"]
    Loop --> ICMP["iphlpapi.dll (Native ICMP)"]
    Loop --> TCP["Async TCP Fallback"]
    Loop --> Trace["tracert -d (Locale-Independent)"]
    Loop --> CF["Cloudflare Speed Test (Isolated Probe + Transfer Clients)"]
```

---

## Quick Start (Windows 10 & 11)

**Prerequisites:** Windows 10 or Windows 11 (64-bit), Python 3.12 (64-bit), and Microsoft Edge WebView2 Runtime (built into Windows 11; automatically checked/installed by `setup.bat` on Windows 10).

```powershell
# 1. Clone the repository
git clone https://github.com/zombieB0Y/UPT.git
cd UPT

# 2. Run one-click setup (checks WebView2 & Python 3.12, creates .venv, installs dependencies)
.\setup.bat

# 3. Launch silently (no console window)
wscript launch.vbs

# Or launch from terminal
.\.venv\Scripts\python.exe main.py
```

Run the test suite:

```powershell
# Fast unit tests
.\.venv\Scripts\pytest.exe -v

# Live smoke test (64-bit ctypes alignment, all servers.json endpoints, traceroute, Cloudflare low-data speed test)
.\.venv\Scripts\python.exe tests\smoke_test.py
```

---

## Customizing `servers.json`

Add new games or swap in custom IPs directly in `servers.json` without editing application code, then click **Reload `servers.json`** in the sidebar:

```json
{
  "version": 1,
  "games": [
    {
      "id": "valorant",
      "name": "Valorant",
      "servers": [
        {
          "id": "val-eu-madrid",
          "name": "Madrid",
          "region": "EU",
          "host": "mad-es-ping.vultr.com",
          "tcp_port": 443,
          "probe": "auto"
        }
      ]
    }
  ]
}
```

Supported `probe` modes: `"auto"` (ICMP with TCP handshake fallback), `"icmp"`, or `"tcp"`.

---

## License

Free and open-source software licensed under the [MIT License](LICENSE).
