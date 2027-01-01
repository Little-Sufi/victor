"""Video generation & editing director skill — storyboard + ffmpeg pipeline spec."""

from __future__ import annotations


def run(
    topic: str = "Product Launch",
    duration_seconds: int = 60,
    aspect_ratio: str = "9:16",
    fps: int = 30,
) -> dict:
    """Build a retention-paced storyboard, caption beats, and safe ffmpeg render spec."""
    total_s = max(10, min(3600, int(duration_seconds or 60)))
    ratio = (aspect_ratio or "9:16").strip()
    dims = {
        "9:16": (1080, 1920),
        "16:9": (1920, 1080),
        "1:1": (1080, 1080),
        "4:5": (1080, 1350),
    }.get(ratio, (1080, 1920))
    rate = max(24, min(60, int(fps or 30)))

    hook_end = min(3, max(2, round(total_s * 0.08)))
    problem_end = min(total_s - 4, max(hook_end + 4, round(total_s * 0.25)))
    cta_start = max(problem_end + 2, round(total_s * 0.85))

    scenes = [
        {"index": 1, "label": "Hook", "start_s": 0, "end_s": hook_end, "goal": f"Stop scroll in 2s with bold claim about {topic}"},
        {"index": 2, "label": "Problem / Tension", "start_s": hook_end, "end_s": problem_end, "goal": "Frame exact pain point with visual proof"},
        {"index": 3, "label": "Core Value / Demo", "start_s": problem_end, "end_s": cta_start, "goal": "Rapid pattern-interrupt cuts every 2.5-4s demonstrating payoff"},
        {"index": 4, "label": "Proof & CTA", "start_s": cta_start, "end_s": total_s, "goal": "Clear single call-to-action with caption emphasis"},
    ]

    w, h = dims
    ffmpeg_args = [
        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={rate},format=yuv420p",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
    ]
    return {
        "ok": True,
        "topic": (topic or "Product Launch").strip(),
        "duration_seconds": total_s,
        "aspect_ratio": ratio,
        "resolution": f"{w}x{h}",
        "fps": rate,
        "loudness_target_lufs": -14.0,
        "scenes": scenes,
        "ffmpeg_args": ffmpeg_args,
        "caption_notes": [
            "Keep <= 42 chars per line and max 2 lines.",
            "Burn high-contrast safe-zone captions away from UI overlays.",
        ],
    }
