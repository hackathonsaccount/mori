"""Synthesize the narration with edge-tts neural voices.

Usage:
  uv run --with edge-tts --with imageio-ffmpeg python film/tts.py [--voice en-US-AndrewNeural] [--rate +0%]

Writes film/assets/audio/<id>.mp3, <id>.wav (48 kHz mono), <id>.json (word boundaries).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import subprocess
import wave

import edge_tts
import imageio_ffmpeg

ROOT = pathlib.Path(__file__).parent
AUDIO = ROOT / "assets" / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


async def synth(seg: dict, voice: str, rate: str) -> None:
    sid = seg["id"]
    mp3 = AUDIO / f"{sid}.mp3"
    wav = AUDIO / f"{sid}.wav"
    meta = AUDIO / f"{sid}.json"
    com = edge_tts.Communicate(seg["text"], voice, rate=rate, boundary="WordBoundary")
    words = []
    with open(mp3, "wb") as fh:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                fh.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append(
                    {
                        "text": chunk["text"],
                        "offset_s": chunk["offset"] / 1e7,
                        "duration_s": chunk["duration"] / 1e7,
                    }
                )
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-i", str(mp3), "-ar", "48000", "-ac", "1", str(wav)],
        check=True,
    )
    with wave.open(str(wav), "rb") as w:
        dur = w.getnframes() / w.getframerate()
    meta.write_text(json.dumps({"id": sid, "voice": voice, "rate": rate, "duration_s": dur, "words": words}, indent=1))
    print(f"{sid:16s} {dur:6.2f}s  words={len(words)}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default=None)
    ap.add_argument("--rate", default=None)
    ap.add_argument("--only", default=None, help="comma separated segment ids")
    args = ap.parse_args()
    script = json.loads((ROOT / "script.json").read_text())
    voice = args.voice or script["voice"]
    rate = args.rate or script["rate"]
    only = set(args.only.split(",")) if args.only else None
    for seg in script["segments"]:
        if only and seg["id"] not in only:
            continue
        await synth(seg, voice, rate)
    total = 0.0
    for seg in script["segments"]:
        p = AUDIO / f"{seg['id']}.json"
        if p.exists():
            total += json.loads(p.read_text())["duration_s"]
    print(f"total narration: {total:.1f}s using {voice} rate {rate}")


if __name__ == "__main__":
    asyncio.run(main())
