"""UPT — Windows 10 & 11 desktop network diagnostic app for gamers."""

from __future__ import annotations

from pathlib import Path

import webview

from backend.api import UptApi

ROOT_DIR = Path(__file__).resolve().parent
UI_INDEX = ROOT_DIR / "ui" / "index.html"
UI_ICON = ROOT_DIR / "ui" / "icon.ico"


def main() -> None:
    api = UptApi(ROOT_DIR / "servers.json")
    window = webview.create_window(
        title="UPT — Gamer Network Diagnostics",
        url=str(UI_INDEX),
        js_api=api,
        width=1280,
        height=820,
        min_size=(1080, 700),
        background_color="#0b0f17",
        text_select=False,
    )
    api._attach_window(window)
    window.events.closing += api._shutdown

    webview.start(
        gui="edgechromium",
        http_server=True,
        debug=False,
        icon=str(UI_ICON) if UI_ICON.is_file() else None,
    )


if __name__ == "__main__":
    main()
