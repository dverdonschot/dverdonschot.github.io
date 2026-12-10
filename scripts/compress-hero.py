#!/usr/bin/env python3
"""Perceptual quality sweep for WebP heroes.

Given a source image (any format), recompresses at descending quality levels,
measures SSIM (perceptual similarity) per channel, and picks the lowest
quality whose worst-channel SSIM still exceeds the target. Writes the winner.

Usage:
  python3 compress-hero.py src.webp out.webp [--target 0.985] [--max-kb 300]
"""
import argparse
import io
import sys

import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity as ssim_fn


def ssim_channels(a: Image.Image, b: Image.Image) -> list[float]:
    aa = np.asarray(a.convert("RGB"), dtype=np.float64) / 255.0
    bb = np.asarray(b.convert("RGB"), dtype=np.float64) / 255.0
    return [ssim_fn(aa[..., c], bb[..., c], data_range=1.0) for c in range(3)]


def encode(img: Image.Image, q: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=q, method=6)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--target", type=float, default=0.985,
                    help="minimum per-channel SSIM vs source (default 0.985)")
    ap.add_argument("--max-kb", type=int, default=300,
                    help="hard size cap in KiB (site guideline)")
    args = ap.parse_args()

    src = Image.open(args.src)
    ref = src.convert("RGB")

    best = None
    rows = []
    for q in (95, 90, 85, 82, 80, 78, 75, 72, 68, 64, 60, 55):
        data = encode(src, q)
        cand = Image.open(io.BytesIO(data))
        sims = ssim_channels(ref, cand)
        worst = min(sims)
        kb = len(data) / 1024
        rows.append((q, worst, kb))
        if worst >= args.target and kb <= args.max_kb:
            best = (q, worst, kb, data)

    print(f"{'q':>4} {'worstSSIM':>10} {'KiB':>8}")
    for q, worst, kb in rows:
        mark = " <-- chosen" if best and q == best[0] else ""
        print(f"{q:>4} {worst:>10.4f} {kb:>8.1f}{mark}")

    if not best:
        # nothing met the SSIM floor: take the largest allowed setting that
        # fits the size cap, if any
        fits = [(q, w, kb, encode(src, q)) for q, w, kb in rows if kb <= args.max_kb]
        if not fits:
            print(f"error: even q=95 exceeds {args.max_kb} KiB", file=sys.stderr)
            return 1
        best = max(fits, key=lambda r: r[1])
        print(f"warning: SSIM target {args.target} unreachable; "
              f"kept q={best[0]} (SSIM {best[1]:.4f})", file=sys.stderr)

    q, worst, kb, data = best
    with open(args.dst, "wb") as f:
        f.write(data)
    print(f"wrote {args.dst}: q={q}, worst-channel SSIM={worst:.4f}, {kb:.1f} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
