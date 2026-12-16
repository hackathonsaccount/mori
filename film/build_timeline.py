"""Assemble film/timeline.json from narration durations.

Scene in/out times, VO start times and final duration are all derived here so
the renderer and the audio mixer read the same clock.
"""
from __future__ import annotations

import json
import math
import pathlib

ROOT = pathlib.Path(__file__).parent
AUDIO = ROOT / "assets" / "audio"

FPS = 30
WIDTH, HEIGHT = 1920, 1080
LEAD = 0.55  # silence before narration starts in every scene

# (scene id, vo segment, chapter label, trailing hold after narration ends)
SCENES = [
    ("hook", "s1_hook", "01 — THE QUESTION", 0.85),
    ("gap", "s2_gap", "02 — THE GAP", 0.85),
    ("mechanism", "s3_mechanism", "03 — THE METHOD", 0.85),
    ("energy", "s4_energy", "04 — THE DEMO", 0.85),
    ("proof", "s5_proof", "05 — NECESSITY", 0.85),
    ("fourgoals", "s6_four_goals", "06 — FOUR GOALS", 0.85),
    ("benchmark", "s7_benchmark", "07 — THE BENCHMARK", 1.55),
    ("close", "s8_close", "08 — THE CLOSE", 5.25),
]


def main() -> None:
    script = json.loads((ROOT / "script.json").read_text())
    vo = {}
    for seg in script["segments"]:
        meta = json.loads((AUDIO / f"{seg['id']}.json").read_text())
        vo[seg["id"]] = {
            "duration_s": meta["duration_s"],
            "text": seg["text"],
            "words": meta["words"],
            "voice": meta["voice"],
            "rate": meta["rate"],
        }
    scenes = []
    cursor = 0.0
    for sid, seg_id, label, tail in SCENES:
        dur = vo[seg_id]["duration_s"]
        vo_start = LEAD
        vo_end = vo_start + dur
        scene_dur = vo_end + tail
        scenes.append(
            {
                "id": sid,
                "vo": seg_id,
                "label": label,
                "start": round(cursor, 4),
                "end": round(cursor + scene_dur, 4),
                "dur": round(scene_dur, 4),
                "vo_start": round(vo_start, 4),
                "vo_end": round(vo_end, 4),
                "vo_start_global": round(cursor + vo_start, 4),
                "vo_end_global": round(cursor + vo_end, 4),
            }
        )
        cursor += scene_dur
    total = round(cursor, 4)
    frames = int(math.ceil(total * FPS))
    timeline = {
        "fps": FPS,
        "width": WIDTH,
        "height": HEIGHT,
        "duration": total,
        "frames": frames,
        "voice": script["voice"],
        "rate": script["rate"],
        "scenes": scenes,
        "vo": vo,
        "audio": {
            "sample_rate": 48000,
            "narration_gain": 0.94,
            "music_gain": 0.30,
        },
    }
    (ROOT / "timeline.json").write_text(json.dumps(timeline, indent=1))
    print(f"timeline: {total:.3f}s  {frames} frames @ {FPS}fps")
    for sc in scenes:
        print(f"  {sc['id']:10s} {sc['start']:7.2f} → {sc['end']:7.2f}  ({sc['dur']:5.2f}s)  vo@{sc['vo_start_global']:.2f}")


if __name__ == "__main__":
    main()
