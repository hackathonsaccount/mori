"""Render the MORI demo film to frames and encode the final MP4.

Pipeline:
  1. Serve film/ locally.
  2. Split the 5169 frames across N worker processes. Each worker owns a
     headless Chromium page (1920x1080) and its own ffmpeg H.264 encoder; frames
     are captured via frameDataURL(t, quality) and piped straight into ffmpeg.
  3. Concatenate the H.264 chunks (stream copy) and mux film/assets/audio/mix.wav.

Usage:
  uv run --with playwright --with imageio-ffmpeg python film/render.py
  # quick partial test (no audio):
  uv run --with playwright --with imageio-ffmpeg python film/render.py --start 0 --end 60 --no-audio --out film/assets/preview/test.mp4
"""
from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import multiprocessing as mp
import pathlib
import queue
import socketserver
import subprocess
import sys
import threading
import time

ROOT = pathlib.Path(__file__).parent
WORK = ROOT / "assets" / "render"
WORK.mkdir(parents=True, exist_ok=True)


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


def worker(wid: int, port: int, start: int, end: int, fps: int, quality: float, ffmpeg: str, out_path: str, progress_q, err_q) -> None:
    from playwright.sync_api import sync_playwright

    n = end - start
    ff = subprocess.Popen(
        [
            ffmpeg, "-y", "-loglevel", "error",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
            "-an",
            "-vf", "scale=in_range=full:in_color_matrix=bt601:out_range=tv:out_color_matrix=bt709,format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-crf", "16",
            "-profile:v", "high", "-level", "4.2",
            "-pix_fmt", "yuv420p", "-r", str(fps), "-g", "60", "-keyint_min", "30", "-sc_threshold", "0",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709",
            out_path,
        ],
        stdin=subprocess.PIPE,
    )
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-background-timer-throttling", "--disable-renderer-backgrounding"])
            page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            console_errors: list[str] = []
            page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))
            ok = False
            last_err = ""
            for attempt in range(5):
                page.goto(f"http://127.0.0.1:{port}/stage.html", wait_until="load")
                try:
                    page.wait_for_function("window.FILM_READY === true || !!window.FILM_ERROR", timeout=90000)
                except Exception as exc:  # noqa: BLE001
                    last_err = f"wait failed: {exc}"
                    continue
                err = page.evaluate("window.FILM_ERROR || null")
                if not err:
                    ok = True
                    break
                last_err = str(err)
                time.sleep(0.4)
            if not ok:
                raise RuntimeError(f"worker {wid}: film failed to init: {last_err}")
            t0 = time.time()
            for i in range(n):
                idx = start + i
                t = idx / fps
                data_url = page.evaluate("([t, q]) => frameDataURL(t, q)", [t, quality])
                raw = base64.b64decode(data_url.split(",", 1)[1])
                ff.stdin.write(raw)
                if i % 120 == 0:
                    progress_q.put((wid, i, n))
            ff.stdin.close()
            rc = ff.wait()
            if rc != 0:
                raise RuntimeError(f"worker {wid}: ffmpeg exited {rc}")
            if console_errors:
                err_q.put(f"worker {wid}: {console_errors[:3]}")
            browser.close()
            progress_q.put((wid, n, n, time.time() - t0))
    except Exception as exc:  # noqa: BLE001
        try:
            ff.kill()
        except Exception:  # noqa: BLE001
            pass
        err_q.put(f"worker {wid}: {exc!r}")
        progress_q.put((wid, -1, n))


def ffmpeg_probe_duration(ffmpeg: str, path: str) -> str:
    proc = subprocess.run([ffmpeg, "-i", path], capture_output=True, text=True)
    for line in proc.stderr.splitlines():
        if "Duration:" in line or "Video:" in line or "Audio:" in line:
            print(line.strip())
    return proc.stderr


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--quality", type=float, default=0.93)
    ap.add_argument("--start", type=int, default=None, help="first frame index (inclusive)")
    ap.add_argument("--end", type=int, default=None, help="last frame index (exclusive)")
    ap.add_argument("--out", default=str(ROOT / "MORI-demo.mp4"))
    ap.add_argument("--audio", default=str(ROOT / "assets" / "audio" / "mix.wav"))
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--keep-chunks", action="store_true")
    args = ap.parse_args()

    from imageio_ffmpeg import get_ffmpeg_exe

    ffmpeg = get_ffmpeg_exe()
    tl = json.loads((ROOT / "timeline.json").read_text())
    fps = int(tl["fps"])
    total = int(tl["frames"])
    start = 0 if args.start is None else max(0, args.start)
    end = total if args.end is None else min(total, args.end)
    n = end - start
    workers = max(1, min(args.workers, n))
    print(f"rendering frames [{start}, {end}) = {n} frames, {workers} workers, quality {args.quality}")

    httpd, port = serve(ROOT)
    ctx = mp.get_context("spawn")
    progress_q = ctx.Queue()
    err_q = ctx.Queue()
    chunk_paths = []
    chunk_sizes = []
    base = n // workers
    extra = n % workers
    cursor = start
    procs = []
    for w in range(workers):
        sz = base + (1 if w < extra else 0)
        chunk_path = str(WORK / f"chunk_{start}_{end}_{w}.mp4")
        chunk_paths.append(chunk_path)
        chunk_sizes.append(sz)
        pr = ctx.Process(target=worker, args=(w, port, cursor, cursor + sz, fps, args.quality, ffmpeg, chunk_path, progress_q, err_q))
        pr.start()
        procs.append(pr)
        cursor += sz

    done = [0] * workers
    totals = chunk_sizes[:]
    started = time.time()
    errors: list[str] = []
    remaining = workers
    while remaining > 0:
        try:
            item = progress_q.get(timeout=1.0)
        except queue.Empty:
            if not any(pr.is_alive() for pr in procs):
                break
            continue
        wid, cur, tot = item[0], item[1], item[2]
        if cur == -1:
            remaining -= 1
            continue
        done[wid] = cur
        if len(item) == 4:
            print(f"worker {wid} finished {tot} frames in {item[3]:.1f}s")
            remaining -= 1
        else:
            elapsed = time.time() - started
            pct = 100.0 * sum(done) / max(1, sum(totals))
            fps_now = sum(done) / max(elapsed, 1e-6)
            print(f"  progress {sum(done)}/{sum(totals)} ({pct:.1f}%)  ~{fps_now:.1f} fps  elapsed {elapsed:.0f}s", flush=True)
    for pr in procs:
        pr.join()
    while not err_q.empty():
        errors.append(err_q.get())
    httpd.shutdown()
    if errors:
        print("ERRORS:")
        for e in errors:
            print(" ", e)
        sys.exit(1)

    # concat chunks
    concat_list = WORK / f"concat_{start}_{end}.txt"
    concat_list.write_text("".join(f"file '{p}'\n" for p in chunk_paths))
    video_only = str(WORK / f"video_{start}_{end}.mp4")
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", video_only],
        check=True,
    )

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if args.no_audio or not pathlib.Path(args.audio).exists():
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", video_only, "-c", "copy", "-movflags", "+faststart", str(out_path)], check=True)
    else:
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error",
                "-i", video_only, "-i", args.audio,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-shortest", "-movflags", "+faststart", str(out_path),
            ],
            check=True,
        )
    if not args.keep_chunks:
        for p in chunk_paths:
            try:
                pathlib.Path(p).unlink()
            except OSError:
                pass
        try:
            pathlib.Path(video_only).unlink()
        except OSError:
            pass
    elapsed = time.time() - started
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"done in {elapsed:.1f}s -> {out_path} ({size_mb:.1f} MB)")
    ffmpeg_probe_duration(ffmpeg, str(out_path))


if __name__ == "__main__":
    main()
