"""Create an SRT caption track from the real voiceover word timings.

Usage:
  uv run python film/make_srt.py
Writes film/MORI-demo.srt
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).parent


def fmt(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> None:
    tl = json.loads((ROOT / "timeline.json").read_text())
    audio = ROOT / "assets" / "audio"
    entries: list[tuple[float, float, str]] = []
    for sc in tl["scenes"]:
        words = json.loads((audio / f"{sc['vo']}.json").read_text())["words"]
        seg_start = float(sc["vo_start_global"])
        chunks: list[list[dict]] = []
        cur: list[dict] = []
        for i, w in enumerate(words):
            cur.append(w)
            nxt = words[i + 1] if i + 1 < len(words) else None
            gap = (nxt["offset_s"] - (w["offset_s"] + w["duration_s"])) if nxt else 999
            text = " ".join(x["text"] for x in cur)
            ends_sentence = w["text"].rstrip().endswith((".", "?", "!", ":"))
            if nxt is None or gap > 0.42 or len(cur) >= 9 or len(text) > 58 or (ends_sentence and len(cur) >= 3):
                chunks.append(cur)
                cur = []
        for ch in chunks:
            start = seg_start + float(ch[0]["offset_s"])
            end = seg_start + float(ch[-1]["offset_s"]) + float(ch[-1]["duration_s"]) + 0.06
            text = " ".join(x["text"] for x in ch)
            entries.append((start, end, text))

    # clamp overlapping tails so caption timings are monotonic
    fixed: list[tuple[float, float, str]] = []
    for i, (start, end, text) in enumerate(entries):
        if i + 1 < len(entries):
            end = min(end, entries[i + 1][0] - 0.03)
        end = max(end, start + 0.2)
        fixed.append((start, end, text))

    lines = []
    for i, (start, end, text) in enumerate(fixed, 1):
        lines.append(f"{i}\n{fmt(start)} --> {fmt(end)}\n{text}\n")
    out = ROOT / "MORI-demo.srt"
    out.write_text("\n".join(lines))
    print(f"wrote {out} ({len(entries)} captions)")


if __name__ == "__main__":
    main()
