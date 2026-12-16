"""Render still previews of the film at chosen times for visual QA.

Usage:
  uv run --with playwright python film/preview.py hook:1.4 hook:6.5 gap:11.2 ...

Each argument is  <scene>:<local seconds>  and is mapped through timeline.json.
Writes PNGs to film/assets/preview/<scene>_<time>.png.
"""
from __future__ import annotations

import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "assets" / "preview"
OUT.mkdir(parents=True, exist_ok=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        pass


class QuietServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 256


def serve(directory: pathlib.Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = QuietServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def main() -> None:
    tl = json.loads((ROOT / "timeline.json").read_text())
    scenes = {s["id"]: s for s in tl["scenes"]}
    specs = []
    for arg in sys.argv[1:]:
        sid, local = arg.split(":")
        sc = scenes[sid]
        t = sc["start"] + float(local)
        specs.append((arg.replace(":", "_"), t, sc["end"] - 0.001))
    httpd, port = serve(ROOT)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        msgs = []
        page.on("console", lambda m: msgs.append(f"{m.type}: {m.text}"))
        page.on("pageerror", lambda e: msgs.append(f"pageerror: {e}"))
        page.goto(f"http://127.0.0.1:{port}/stage.html", wait_until="load")
        page.wait_for_function("window.FILM_READY === true || !!window.FILM_ERROR", timeout=60000)
        err = page.evaluate("window.FILM_ERROR || null")
        if err:
            print("FILM_ERROR:", err)
        for label, t, _ in specs:
            page.evaluate("(t) => renderFrame(t)", t)
            path = OUT / f"{label}.png"
            page.locator("#film").screenshot(path=str(path))
            print("preview", label, "t=", round(t, 2), path.stat().st_size // 1024, "KB")
        relevant = [m for m in msgs if "phrase not found" in m or "error" in m.lower() or "warn" in m.lower()]
        for m in relevant[:20]:
            print("console:", m)
        browser.close()
    httpd.shutdown()


if __name__ == "__main__":
    main()
