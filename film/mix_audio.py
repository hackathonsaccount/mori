"""Build the final stereo soundtrack for the MORI demo film.

- Places the real narration segments (film/assets/audio/*.wav) at the timeline's
  vo_start_global positions.
- Synthesises a quiet, original ambient bed (pads, felt-piano notes, air) with
  numpy only — no samples, no external assets, deterministic.
- Ducks the bed under narration, mixes to 48 kHz stereo, writes film/assets/audio/mix.wav.

Usage:
  uv run --with numpy python film/mix_audio.py
"""
from __future__ import annotations

import json
import math
import pathlib
import wave

import numpy as np

ROOT = pathlib.Path(__file__).parent
AUDIO = ROOT / "assets" / "audio"
SR = 48000


def read_wav_mono(path: pathlib.Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == SR, f"{path}: expected 48 kHz"
        nch = w.getnchannels()
        raw = w.readframes(w.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if nch > 1:
        data = data.reshape(-1, nch).mean(axis=1)
    return data


def write_wav_stereo(path: pathlib.Path, stereo: np.ndarray) -> None:
    clipped = np.clip(stereo, -0.985, 0.985)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def midi(note: int) -> float:
    return 440.0 * 2.0 ** ((note - 69) / 12.0)


# Warm, calm progression in D major (MIDI notes, low-to-high voicings).
CHORDS = [
    [38, 45, 50, 54, 57, 61, 64, 69],   # D  (D2 A2 D3 F#3 A3 C#4 E4 A4)  Dmaj9
    [35, 42, 47, 50, 54, 57, 62, 66],   # Bm11-ish (B1 F#2 B2 D3 F#3 A3 D4 F#4)
    [31, 43, 47, 50, 54, 57, 61, 66],   # Gmaj9 (G1 G2 B2 D3 F#3 A3 C#4 F#4)
    [33, 40, 45, 50, 54, 57, 59, 64],   # A add9/sus (A1 E2 A2 D3 F#3 A3 B3 E4)
]
CHORD_LEN = 6.4  # seconds per chord, crossfaded


def synth_bed(duration: float, n: int) -> np.ndarray:
    """Return stereo bed at [n, 2], raw level (before music_gain)."""
    rng = np.random.default_rng(1729)
    t_all = np.arange(n, dtype=np.float64) / SR
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    # ----- slow evolving pad -----
    chord_count = int(math.ceil(duration / CHORD_LEN)) + 1
    for ci in range(chord_count):
        start = ci * CHORD_LEN
        if start >= duration:
            break
        seg_len = int((CHORD_LEN + 2.4) * SR)
        seg_t = np.arange(seg_len, dtype=np.float64) / SR
        # raised-cosine envelope with long crossfades
        att, rel = 2.1, 2.4
        env = np.ones(seg_len, dtype=np.float64)
        na = int(att * SR)
        nr = int(rel * SR)
        env[:na] = 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, na))
        env[-nr:] = 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, nr))
        seg = np.zeros(seg_len, dtype=np.float64)
        seg_r = np.zeros(seg_len, dtype=np.float64)
        chord = CHORDS[ci % len(CHORDS)]
        for vi, note in enumerate(chord):
            f = midi(note)
            # only mellow partials
            for h, amp in ((1, 1.0), (2, 0.26), (3, 0.075)):
                # tiny deterministic detune per voice and partial for chorus width
                det = 1.0 + 0.0011 * math.sin(ci * 1.7 + vi * 2.3 + h)
                lfo_phase = rng.uniform(0, 2 * math.pi)
                lfo_rate = rng.uniform(0.035, 0.085)
                lfo = 1.0 + 0.16 * np.sin(2 * math.pi * lfo_rate * seg_t + lfo_phase)
                ph = 2 * math.pi * f * h * det * seg_t
                a = amp * (0.11 / (1.0 + 0.38 * vi)) * (1.0 / h) ** 1.2
                tone = np.sin(ph)
                pan = 0.5 + 0.34 * math.sin(vi * 1.31 + h * 0.7 + ci * 0.4)
                seg += a * tone * lfo * (1.0 - pan * 0.55)
                seg_r += a * tone * lfo * (0.45 + pan * 0.55)
        i0 = int(start * SR) - int(att * 0.55 * SR)
        i0 = max(0, i0)
        take = min(seg_len, n - i0)
        if take > 0:
            left[i0:i0 + take] += seg[:take] * env[:take]
            right[i0:i0 + take] += seg_r[:take] * env[:take]

    # pads are built only from mellow low harmonics; a soft moving-average pass
    # keeps the top end rounded without an audible filter sweep.
    ker = np.hanning(257)
    ker /= ker.sum()
    left = np.convolve(left, ker, mode="same")
    right = np.convolve(right, ker, mode="same")

    # ----- sparse felt-piano notes (chord tones) -----
    # onset grid: every 3.2 s with a simple deterministic motif and rests
    motif_scale = [62, 66, 69, 73, 74, 78, 81, 85]  # D major pentatonic-ish upper tones
    piano_l = np.zeros(n, dtype=np.float64)
    piano_r = np.zeros(n, dtype=np.float64)
    motif = [0, None, 2, 4, None, 3, 1, None, 2, None, 5, 3, None, 4, 2, None]
    step = 3.2
    k = 0
    onset = 2.4
    while onset < duration - 3.0:
        deg = motif[k % len(motif)]
        if deg is not None:
            ci = int(onset // CHORD_LEN) % len(CHORDS)
            chord = CHORDS[ci]
            # pick a chord tone above C4 and optionally lift to pentatonic colour
            upper = [m + 12 for m in chord if 50 <= m <= 74]
            note = upper[(deg * 2 + k) % len(upper)] if upper else 69
            if k % 3 == 0:
                note = motif_scale[(deg + k) % len(motif_scale)]
            f = midi(note)
            dur = 4.6
            m = int(dur * SR)
            tt = np.arange(m, dtype=np.float64) / SR
            envp = (1.0 - np.exp(-tt / 0.012)) * np.exp(-tt / 1.35)
            tone = (
                1.0 * np.sin(2 * math.pi * f * tt)
                + 0.30 * np.sin(2 * math.pi * 2.0 * f * tt + 0.3) * np.exp(-tt / 0.9)
                + 0.10 * np.sin(2 * math.pi * 3.01 * f * tt + 0.9) * np.exp(-tt / 0.5)
                + 0.05 * np.sin(2 * math.pi * 0.5 * f * tt)
            )
            v = envp * tone * 0.085
            i0 = int(onset * SR)
            take = min(m, n - i0)
            if take > 0:
                pan = 0.5 + 0.28 * math.sin(k * 1.9)
                piano_l[i0:i0 + take] += v[:take] * (1.0 - pan * 0.6)
                piano_r[i0:i0 + take] += v[:take] * (0.4 + pan * 0.6)
        onset += step
        k += 1

    # cheap convolution reverb for the piano (decaying filtered noise)
    ir_len = int(1.8 * SR)
    tir = np.arange(ir_len, dtype=np.float64) / SR
    ir_noise = rng.standard_normal(ir_len) * np.exp(-tir / 0.55)
    # smooth IR noise (mellow)
    kernel = np.hanning(65)
    kernel /= kernel.sum()
    ir_noise = np.convolve(ir_noise, kernel, mode="same")
    ir_noise[: int(0.012 * SR)] *= np.linspace(0, 1, int(0.012 * SR))
    nfft = 1 << int(math.ceil(math.log2(n + ir_len)))
    def conv(x: np.ndarray) -> np.ndarray:
        y = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(ir_noise, nfft), nfft)[:n]
        return y
    wet_l = conv(piano_l)
    wet_r = conv(piano_r)
    piano_l = piano_l + 0.55 * wet_l
    piano_r = piano_r + 0.55 * wet_r

    # ----- air / texture -----
    noise = rng.standard_normal(n)
    # band-limited around ~900 Hz with slow amplitude motion; smooth twice
    kernel2 = np.hanning(129)
    kernel2 /= kernel2.sum()
    air = np.convolve(noise, kernel2, mode="same")
    air = np.convolve(air, kernel2, mode="same")
    air_gain = 0.018
    air_l = air * air_gain * (0.7 + 0.3 * np.sin(2 * math.pi * 0.045 * t_all))
    air_r = np.roll(air, int(0.011 * SR)) * air_gain * (0.7 + 0.3 * np.sin(2 * math.pi * 0.038 * t_all + 1.0))

    # scene-boundary air swells (very subtle)
    swell = np.zeros(n, dtype=np.float64)
    # boundaries injected by caller via global SCENE_BOUNDS
    for b in SCENE_BOUNDS:
        if b <= 0.5:
            continue
        i1 = int(b * SR)
        dur_s = 1.5
        m = int(dur_s * SR)
        i0 = i1 - m // 2
        lo, hi = max(0, i0), min(n, i0 + m)
        if hi <= lo:
            continue
        x = (np.arange(lo, hi) - i0) / m
        swell[lo:hi] += 0.5 - 0.5 * np.cos(2 * math.pi * x)  # hump centred on boundary
    swell_env = 1.0 + 0.35 * swell

    L = (left * swell_env + piano_l + air_l * swell_env) * 0.9
    R = (right * swell_env + piano_r + air_r * swell_env) * 0.9
    bed = np.stack([L, R], axis=1)

    # normalise bed to a known RMS so music_gain is meaningful
    rms = float(np.sqrt(np.mean(bed ** 2)))
    bed *= 0.14 / max(rms, 1e-9)  # raw rms 0.14 -> * music_gain(0.30) ≈ -27.5 dBFS
    return bed.astype(np.float32)


SCENE_BOUNDS: list[float] = []


def main() -> None:
    tl = json.loads((ROOT / "timeline.json").read_text())
    fps = tl["fps"]
    duration = tl["frames"] / fps  # exact video duration 172.3 s
    n = int(round(duration * SR))
    audio_cfg = tl.get("audio", {})
    narration_gain = float(audio_cfg.get("narration_gain", 0.94))
    music_gain = float(audio_cfg.get("music_gain", 0.30))

    SCENE_BOUNDS.clear()
    SCENE_BOUNDS.extend(float(s["start"]) for s in tl["scenes"])

    vo = np.zeros(n, dtype=np.float64)
    env_raw = np.zeros(n, dtype=np.float64)
    for sc in tl["scenes"]:
        wav = read_wav_mono(AUDIO / f"{sc['vo']}.wav")
        i0 = int(round(sc["vo_start_global"] * SR))
        take = min(len(wav), n - i0)
        if take <= 0:
            continue
        vo[i0:i0 + take] += wav[:take].astype(np.float64)
        env_raw[i0:i0 + take] = np.maximum(env_raw[i0:i0 + take], np.abs(wav[:take]))

    # smooth VO activity into a ducking envelope (350 ms hann)
    win_len = int(0.42 * SR)
    win = np.hanning(win_len)
    win /= win.sum()
    env_s = np.convolve(env_raw, win, mode="same")
    env_s = np.clip(env_s / 0.06, 0.0, 1.0)
    # additional slow release: smooth again
    env_s = np.convolve(env_s, win, mode="same")
    env_s = np.clip(env_s, 0.0, 1.0)
    duck = 1.0 - 0.42 * env_s

    bed = synth_bed(duration, n).astype(np.float64)
    # global music fades
    t = np.arange(n, dtype=np.float64) / SR
    fade_in = np.clip(t / 2.2, 0, 1)
    fade_in = 0.5 - 0.5 * np.cos(fade_in * math.pi)
    fade_out = np.clip((duration - t) / 3.4, 0, 1)
    fade_out = 0.5 - 0.5 * np.cos(fade_out * math.pi)
    bed_env = (fade_in * fade_out)[:, None]
    bed = bed * bed_env * duck[:, None] * music_gain

    vo_st = np.stack([vo, vo], axis=1) * narration_gain
    mix = bed + vo_st

    # short master fades at very edges to avoid clicks
    edge = int(0.06 * SR)
    mix[:edge] *= np.linspace(0, 1, edge)[:, None]
    mix[-edge:] *= np.linspace(1, 0, edge)[:, None]

    peak = float(np.max(np.abs(mix)))
    if peak > 0.97:
        # gentle soft-knee limiter
        x = mix / peak
        mix = np.tanh(x * 1.06) / np.tanh(1.06)
        mix *= 0.97
    write_wav_stereo(AUDIO / "mix.wav", mix)

    vo_rms = float(np.sqrt(np.mean((vo_st ** 2))))
    bed_rms = float(np.sqrt(np.mean((bed ** 2))))
    mix_rms = float(np.sqrt(np.mean((mix ** 2))))
    print(f"wrote {AUDIO / 'mix.wav'}  dur={duration:.3f}s  peak={float(np.max(np.abs(mix))):.3f}")
    print(f"rms  narration={vo_rms:.4f}  bed={bed_rms:.4f}  mix={mix_rms:.4f}")


if __name__ == "__main__":
    main()
