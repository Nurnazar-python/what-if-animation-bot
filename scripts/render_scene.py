"""Generic narrated cutout-style renderer driven by timing.json.

Usage:
  python scripts/render_scene.py --config config.json --out out/slug/video.mp4 [--stills]

config.json:
  {"slug":"...", "title":"...", "topic":"...", "format":"short"|"long",
   "duration": 75, "voice":"public/slug/voice.wav", "timing":"public/slug/timing.json"}
"""
import argparse
import json
import math
import os
import subprocess
import sys

import cairo
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skill"))
import engine as E

W, H, FPS = 1920, 1080, 30
MOODS_CYCLE = ["dusk", "gold", "night", "day"]
CAST_CYCLE = ["you", "hero", "boone", "rich", "boss", "friend1", "sheriff"]
POSE_CYCLE = ["idle", "hips", "point", "present", "think", "wave", "shrug"]
EXPR_CYCLE = ["neutral", "happy", "shock", "sly", "think", "worried"]


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def load(cfg_path):
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(cfg["timing"], encoding="utf-8") as f:
        timing = json.load(f)
    return cfg, timing


def make_shots(cfg, timing):
    """One shot per narration sentence, 3-8s each, cycling sets/poses/overlays."""
    fmt = cfg.get("format", "short")
    if isinstance(timing, dict):
        sentences = timing.get("sentences", timing.get("lines", []))
    else:
        sentences = timing
    # align.py writes a list of paragraphs; each paragraph is a list of sentence dicts
    if sentences and isinstance(sentences[0], list):
        sentences = sentences[0]
    shots = []
    for i, s in enumerate(sentences):
        start = float(s.get("t0", s.get("start", s.get("s", i * 4))))
        end = float(s.get("t1", s.get("end", s.get("e", start + 4))))
        text = s.get("text", s.get("t", ""))
        shots.append({
            "start": start, "end": end, "text": text,
            "mood": MOODS_CYCLE[i % len(MOODS_CYCLE)],
            "who": CAST_CYCLE[i % len(CAST_CYCLE)],
            "pose": POSE_CYCLE[i % len(POSE_CYCLE)],
            "expr": EXPR_CYCLE[i % len(EXPR_CYCLE)],
            "overlay": i,
        })
    return shots


def draw_shot(c, shot, local_t, fmt):
    m = E.MOODS[shot["mood"]]
    E.sky(c, m)
    E.sun(c, int(W * 0.72), int(H * 0.26), int(H * 0.09), m)
    E.skyline(c, int(H * 0.62), m, local_t, far=True)
    E.skyline(c, int(H * 0.7), m, local_t, far=False)

    # slow push-in + slight drift
    zoom = 1.0 + 0.13 * ease(local_t / max(0.001, shot["end"] - shot["start"]))
    c.save()
    c.translate(W / 2, H / 2)
    c.scale(E.S(zoom), E.S(zoom))
    c.translate(-W / 2 + math.sin(local_t * 0.2) * 8, -H / 2)

    cx = W * (0.42 if fmt == "short" else 0.38)
    cy = H * (0.60 if fmt == "short" else 0.72)
    scale = 1.0 if fmt == "short" else 1.25
    c.save()
    c.translate(cx, cy)
    c.scale(scale, scale)
    blink = (local_t % 3.6) < 0.14
    E.character(c, shot["who"], local_t, pose=shot["pose"], expr=shot["expr"], blink=blink, seed=shot["overlay"])
    c.restore()
    c.restore()

    E.dust(c, local_t, m.get("dust", (1, 1, 1)))
    i = shot["overlay"]
    if i == 0:
        E.tag(c, local_t, 0.6, W * 0.08, H * 0.16, shot.get("title", "THE STORY"), "the narrator")
    elif i % 5 == 2:
        E.stamp(c, local_t, 0.5, W * 0.66, H * 0.12, "BOUNTY $2,500")
    elif i % 5 == 3:
        E.bigword(c, local_t, 0.4, W * 0.1, H * 0.3, shot.get("text", "")[:18])
    elif shot.get("text"):
        E.caption(c, local_t, 0.2, max(0.2, shot["end"] - shot["start"] - 0.2), shot["text"][:90], y=H * 0.9)
    E.vignette(c, 0.6)


def shot_at(shots, t):
    for s in shots:
        if s["start"] <= t < s["end"]:
            return s
    return shots[-1]


def render(cfg, shots, out_path, stills=False):
    global W, H, FPS
    fmt = cfg.get("format", "short")
    if fmt == "short":
        E.W, E.H = W, H = 1080, 1920
    else:
        E.W, E.H = W, H = 1920, 1080
    E.FPS = FPS = 30
    duration = cfg.get("duration", shots[-1]["end"] if shots else 30)
    total = int(duration * FPS)

    if stills:
        os.makedirs(out_path, exist_ok=True)
        for idx in [0, total // 3, 2 * total // 3, max(0, total - 1)]:
            draw_frame(idx, shots, fmt, os.path.join(out_path, f"qc_{idx:05d}.png"))
        return

    tmp_video = out_path + ".silent.mp4"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
        "-video_size", f"{W}x{H}", "-framerate", str(FPS), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", tmp_video,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i in range(total):
            surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
            c = cairo.Context(surf)
            s = shot_at(shots, i / FPS)
            draw_shot(c, s, max(0.0, i / FPS - s["start"]), fmt)
            proc.stdin.write(bytes(surf.get_data()))
            if i % (FPS * 5) == 0:
                print(f"frame {i}/{total}", flush=True)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", errors="ignore")
    code = proc.wait()
    if code != 0:
        raise RuntimeError(f"ffmpeg encode failed ({code}): {err[-2000:]}")
    # Mux the narration in a separate pass so an audio problem cannot kill the frame pipe.
    voice = cfg.get("voice")
    if voice and os.path.exists(voice):
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-i", tmp_video, "-i", voice,
            "-c:v", "copy", "-c:a", "aac", "-shortest", out_path,
        ], check=True)
        os.remove(tmp_video)
    else:
        os.replace(tmp_video, out_path)


def draw_frame(frame, shots, fmt, out_png):
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(surf)
    s = shot_at(shots, frame / FPS)
    draw_shot(c, s, max(0.0, frame / FPS - s["start"]), fmt)
    surf.write_to_png(out_png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stills", action="store_true")
    args = ap.parse_args()
    cfg, timing = load(args.config)
    shots = make_shots(cfg, timing)
    render(cfg, shots, args.out, args.stills)


if __name__ == "__main__":
    main()
