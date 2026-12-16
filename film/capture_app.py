"""Capture real product screenshots from the running MORI app with Playwright.

Usage:  uv run --with playwright python film/capture_app.py
Writes PNG/JPEG stills + live-run frames to film/assets/shots/.
"""
from __future__ import annotations

import pathlib
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
SHOTS = pathlib.Path(__file__).parent / "assets" / "shots"
SHOTS.mkdir(parents=True, exist_ok=True)

VW, VH, DSF = 1600, 1000, 1.5


def log(*a):
    print(*a, flush=True)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            viewport={"width": VW, "height": VH},
            device_scale_factor=DSF,
            reduced_motion="reduce",
        )
        page = ctx.new_page()
        page.set_default_timeout(30000)

        def settle(ms=350):
            page.wait_for_timeout(ms)

        def shot(name: str, selector: str | None = None, scroll_top: bool = True):
            path = SHOTS / f"{name}.png"
            if selector:
                el = page.locator(selector).first
                el.scroll_into_view_if_needed()
                settle(180)
                el.screenshot(path=str(path))
            else:
                if scroll_top:
                    page.evaluate("window.scrollTo(0, 0)")
                    settle(200)
                page.screenshot(path=str(path))
            log("shot", name, path.stat().st_size // 1024, "KB")

        def open_landing():
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_selector(".challenge")
            page.wait_for_function("document.querySelectorAll('.challenge').length === 4")
            page.wait_for_function("document.querySelector('.engine-chip__text')?.textContent?.includes('53')")
            settle(500)

        def run_goal(index: int, live_prefix: str | None = None, live_every_ms: int = 140, live_max: int = 26):
            open_landing()
            page.locator(".challenge").nth(index).click()
            if live_prefix:
                n = 0
                t_end = time.time() + 30
                while n < live_max and time.time() < t_end:
                    if page.locator(".cert").count() > 0:
                        break
                    page.screenshot(
                        path=str(SHOTS / f"{live_prefix}_{n + 1:02d}.jpg"),
                        type="jpeg",
                        quality=90,
                    )
                    n += 1
                    page.wait_for_timeout(live_every_ms)
                log("live frames", live_prefix, n)
            page.wait_for_selector(".cert")
            page.wait_for_selector(".arch-card")
            settle(650)

        # 1. Landing -----------------------------------------------------------
        open_landing()
        shot("landing")
        shot("landing_challenges", ".challenges")
        shot("landing_how", ".how")

        # 2. Energy run (live frames + result) ---------------------------------
        run_goal(0, live_prefix="energy_live")
        shot("energy_top")
        shot("energy_cert", ".cert")
        shot("energy_cert_verified", ".cert__verified")
        shot("energy_stages", ".stage-section")
        shot("energy_arch", ".arch-card")
        shot("energy_graph", ".plan-graph")
        shot("energy_candidates", ".candidates-card")
        shot("energy_necessity", ".necessity-card")
        shot("energy_proof_cases", ".proof")

        # click the latent node in the plan graph
        try:
            node = page.locator(".graph-svg g.gnode", has_text="Viterbi Decoder").first
            node.click(force=True)
            settle(400)
            shot("energy_graph_selected", ".arch-card")
            log("graph node clicked")
        except Exception as exc:  # pragma: no cover
            log("graph node click failed:", exc)

        # adversary tab
        try:
            page.locator(".proof__tab", has_text="Adversary").click()
            settle(450)
            shot("energy_adversary", ".proof")
            shot("energy_ablation_list", ".ablation")
            page.locator(".proof__tab", has_text="Artifacts").click()
            settle(450)
            shot("energy_artifacts", ".proof")
        except Exception as exc:  # pragma: no cover
            log("proof tabs failed:", exc)

        # 3. Counterfactual: remove viterbi_decode -----------------------------
        try:
            sel = page.locator('select[aria-label="Component to remove"]').first
            sel.scroll_into_view_if_needed()
            settle(150)
            shot("energy_cf_box", ".cf-box")
            sel.select_option("viterbi_decode")
            settle(150)
            page.locator(".cf-box button", has_text="Re-run without it").click()
            n = 0
            t_end = time.time() + 30
            while n < 30 and time.time() < t_end:
                if page.locator(".cf-chip").count() > 0 and page.locator(".cert").count() > 0:
                    break
                page.screenshot(path=str(SHOTS / f"cf_live_{n + 1:02d}.jpg"), type="jpeg", quality=90)
                n += 1
                page.wait_for_timeout(120)
            log("cf live frames", n)
            page.wait_for_selector(".cf-chip")
            page.wait_for_selector(".cert .cert__cf")
            settle(650)
            shot("cf_top")
            shot("cf_cert", ".cert")
            shot("cf_arch", ".arch-card")
            shot("cf_candidates", ".candidates-card")
            shot("cf_necessity", ".necessity-card")
            shot("cf_proof", ".proof")
        except Exception as exc:  # pragma: no cover
            log("counterfactual failed:", exc)
            page.screenshot(path=str(SHOTS / "cf_error.png"))

        # 4. Features run -------------------------------------------------------
        try:
            run_goal(1, live_prefix="features_live", live_every_ms=60, live_max=16)
            shot("features_top")
            shot("features_cert", ".cert")
            shot("features_arch", ".arch-card")
            shot("features_proof", ".proof")
        except Exception as exc:  # pragma: no cover
            log("features failed:", exc)

        # 5. Sensors run --------------------------------------------------------
        try:
            run_goal(2, live_prefix="sensors_live", live_every_ms=120, live_max=20)
            shot("sensors_top")
            shot("sensors_cert", ".cert")
            shot("sensors_arch", ".arch-card")
        except Exception as exc:  # pragma: no cover
            log("sensors failed:", exc)

        # 6. Audit run ----------------------------------------------------------
        try:
            run_goal(3, live_prefix="audit_live", live_every_ms=100, live_max=20)
            shot("audit_top")
            shot("audit_cert", ".cert")
            shot("audit_arch", ".arch-card")
        except Exception as exc:  # pragma: no cover
            log("audit failed:", exc)

        # 7. Capability map -----------------------------------------------------
        try:
            page.goto(BASE + "/#/map/viterbi_decode", wait_until="networkidle")
            page.wait_for_selector(".map-page")
            settle(1100)
            shot("map_viterbi")
            shot("map_page", ".map-page")
            page.goto(BASE + "/#/map", wait_until="networkidle")
            page.wait_for_selector(".map-page")
            settle(900)
            shot("map_overview")
        except Exception as exc:  # pragma: no cover
            log("map failed:", exc)

        # 8. Benchmark ----------------------------------------------------------
        try:
            page.goto(BASE + "/#/benchmark", wait_until="networkidle")
            page.wait_for_selector(".bench-headlines")
            settle(1100)
            shot("benchmark_top")
            shot("benchmark_page", ".bench-page")
            shot("benchmark_headlines", ".bench-headlines")
        except Exception as exc:  # pragma: no cover
            log("benchmark failed:", exc)

        # 9. Method -------------------------------------------------------------
        try:
            page.goto(BASE + "/#/method", wait_until="networkidle")
            page.wait_for_selector(".method-page, .method, main")
            settle(900)
            shot("method_top")
            shot("method_page", "main")
        except Exception as exc:  # pragma: no cover
            log("method failed:", exc)

        # 10. Outside contracts (typed prompt + decline) -------------------------
        try:
            open_landing()
            page.locator("#mori-prompt").fill("Write me a sonnet about the ocean at dusk.")
            settle(900)
            shot("landing_typed")
            page.locator(".composer__submit").click()
            page.wait_for_selector(".unsupported")
            settle(600)
            shot("unsupported")
        except Exception as exc:  # pragma: no cover
            log("unsupported failed:", exc)

        browser.close()
    log("done")


if __name__ == "__main__":
    main()
