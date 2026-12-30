# UPT — Gamer Network Diagnostics

A free, open-source Windows 11 desktop network diagnostic app for gamers built with **Python 3.12 + PyWebView** (Edge WebView2).

## Features

- **Game Ping Tester**
  - Loads configurable regional endpoints from `servers.json` grouped by game (**Valorant** EU/NA/AP, **CS2**, **League of Legends**, **Fortnite**, **Apex Legends**).
  - Runs bounded concurrent async probes using unprivileged native Windows ICMP (`iphlpapi.dll` `IcmpSendEcho`, no admin prompt required) with automatic **TCP handshake fallback**.
  - Pre-resolves DNS once per target (with retry backoff) before timed probes so lookup latency never skews sample #1 or jitter.
  - Reports **Min**, **Avg**, **Median**, **Jitter** (mean absolute difference between consecutive successful samples), and **Packet Loss %**.
  - Auto-sorts by lowest average ping (unreachable servers pinned to the bottom), remembers your last Game/Region filter, shows the filtered target count on **Run Ping Test (N)**, and includes a per-row quick **Ping** button.
  - Built-in **Quick Traceroute** slide-over drawer (`tracert -d`, hidden console window, locale-independent RTT/IP/`*` hop parsing).
- **Continuous Monitor**
  - Track any configured server or custom IP/hostname at `500 ms`, `1 s`, or `2 s` intervals.
  - High-DPI HTML5 `<canvas>` live latency chart with `40 ms` / `80 ms` threshold guides, packet-loss markers, hover tooltips, and rolling stats.
- **Speed Test & Bufferbloat**
  - Measures **download Mbps**, **upload Mbps**, **unloaded vs. loaded latency**, **jitter**, Cloudflare **PoP**, and **bufferbloat grade (`A+`–`F`)** via `speed.cloudflare.com/__down` and `/__up`.
  - Uses a dedicated `httpx.AsyncClient` for latency probes separate from bulk transfer streams so local pool contention doesn't distort bufferbloat.
  - Includes a **Quick / Low-Data Mode** toggle (`~8 MB` down / `2 MB` up) for metered connections and resilient chunked uploads with stall timeouts.
- **Clean Dark Dashboard & Reporting**
  - Dark-themed UI with custom scrollbars, sticky table header, custom app icon, and sidebar navigation across **Game Ping**, **Continuous Monitor**, and **Speed Test**.
  - Persistent **Copy / Export Report** menu to copy or save unified **JSON** or **CSV** diagnostic reports.

## Customizing `servers.json`

Add new games or swap in custom IPs directly in `servers.json` without touching any application code, then click **Reload `servers.json`** in the sidebar:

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

## Quick Start

**Requirements:** Windows 11 (Microsoft Edge WebView2 Runtime included) and Python 3.12 (64-bit).

```powershell
# Create virtual environment and install dependencies
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# Launch with no console window (double-click or run):
wscript launch.vbs

# Or launch from terminal:
.\.venv\Scripts\python.exe main.py
```

## Testing

```powershell
# Fast unit tests (stats, config validation, locale-independent traceroute parser, exporters)
.\.venv\Scripts\pytest.exe -v

# Live smoke test (64-bit ctypes ICMP alignment, all servers.json endpoints, traceroute, Cloudflare low-data speed test)
.\.venv\Scripts\python.exe tests\smoke_test.py
```

## License

This project is free and open-source software licensed under the [MIT License](LICENSE).
