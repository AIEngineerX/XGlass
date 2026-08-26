"""Perceptual hashing.

A profile picture is reduced to a 256-bit fingerprint describing its coarse
light/dark structure rather than its pixels, so re-encoding, rescaling and
recolouring barely move it. Cropping *does* move it, so the reference image is
fingerprinted at several crop levels instead — buying crop resistance once, at
reference-build time, rather than demanding it of a single hash at match time.
"""
from __future__ import annotations

import math
from typing import Iterable, List, Sequence

import numpy as np
from PIL import Image, ImageOps

HASH_SIZE = 16
BITS = HASH_SIZE * HASH_SIZE          # 256
# Cropping and padding a very small picture produces a zero-size box, which
# Pillow rejects. X does serve tiny avatars, and an upload can be any size, so
# anything smaller than this is scaled up first. A picture this small carries
# almost no signal either way; the point is not to crash.
MIN_WORKING_SIZE = 64
# Measured against 68 unrelated real profile pictures, the closest genuinely
# unrelated pair sits at 78 — so a threshold of 78 has no margin at all. The
# earlier figure of 104 came from a single scan's candidate pool, which was not
# a representative sample. 70 keeps the furthest confirmed real copy (70) while
# putting 8 bits between it and the nearest unrelated picture.
#
# Re-measure with `python -m tests.calibrate` before changing this.
DEFAULT_THRESHOLD = 70                # see docs/METHODOLOGY.md

# Crop levels the reference is fingerprinted at, as a fraction trimmed per side.
CROP_LEVELS: Sequence[float] = (0.0, 0.05, 0.10, 0.16, 0.22)
# Zoom-outs, for copies pasted onto a padded background. Each is rendered on
# white and on black, because X letterboxes both ways.
PAD_LEVELS: Sequence[float] = (0.06, 0.12)

_dct_cache: dict[int, np.ndarray] = {}


def _dct_matrix(n: int) -> np.ndarray:
    if n not in _dct_cache:
        k = np.arange(n).reshape(-1, 1)
        x = np.arange(n).reshape(1, -1)
        m = np.cos(np.pi * (2 * x + 1) * k / (2 * n))
        m[0] *= 1 / math.sqrt(2)
        _dct_cache[n] = m * math.sqrt(2 / n)
    return _dct_cache[n]


def phash(img: Image.Image, hash_size: int = HASH_SIZE, factor: int = 4) -> int:
    """DCT perceptual hash. Returns a hash_size**2-bit integer.

    The DC term is excluded from the median so a flat image does not degenerate
    into a hash of all ones.
    """
    n = hash_size * factor
    grey = ImageOps.grayscale(img).resize((n, n), Image.Resampling.LANCZOS)
    a = np.asarray(grey, dtype=np.float64)
    d = _dct_matrix(n)
    low = (d @ a @ d.T)[:hash_size, :hash_size].flatten()
    bits = low > np.median(low[1:])
    out = 0
    for b in bits:
        out = (out << 1) | int(b)
    return out


def hamming(a: int, b: int) -> int:
    """Number of differing bits."""
    return (a ^ b).bit_count()


def _crop(img: Image.Image, frac: float) -> Image.Image:
    if frac <= 0:
        return img
    w, h = img.size
    box = (int(w * frac), int(h * frac), int(w * (1 - frac)), int(h * (1 - frac)))
    return img.crop(box).resize((w, h), Image.Resampling.LANCZOS)


def _pad(img: Image.Image, frac: float, colour=(255, 255, 255)) -> Image.Image:
    w, h = img.size
    canvas = Image.new("RGB", (w, h), colour)
    inner = img.resize((int(w * (1 - 2 * frac)), int(h * (1 - 2 * frac))), Image.Resampling.LANCZOS)
    canvas.paste(inner, (int(w * frac), int(h * frac)))
    return canvas


# The reference set is deliberately small. Two extensions were tried, measured,
# and rejected — every added variant is another surface an unrelated image can
# match against:
#
#   Off-centre crops. Corner-anchored windows match a crop at exactly the
#   reference level at distance 0, but one two percentage points away sits at
#   100+ and is missed. Centred crops interpolate between levels because only
#   the scale changes; off-centre crops reframe different content, so they do
#   not. The coverage is a set of narrow islands, not a range.
#
#   Black letterbox padding. It caught padded copies at distance 4, but a black
#   border dominates the DCT: an unrelated dark image came within 76 bits of a
#   threshold of 78. Two bits of margin is not margin.
#
# Both remain known gaps. See docs/METHODOLOGY.md.


def reference_set(img: Image.Image, hash_size: int = HASH_SIZE) -> List[int]:
    """Fingerprint the reference across crop levels, padding, and mirroring.

    This is the change that makes the whole approach work: a 12% crop sits at
    24/64 bits against a single hash — inside the noise floor — but at 4/64
    against this set.
    """
    img = img.convert("RGB")
    if min(img.size) < MIN_WORKING_SIZE:
        scale = MIN_WORKING_SIZE / min(img.size)
        img = img.resize((max(int(img.width * scale), MIN_WORKING_SIZE),
                          max(int(img.height * scale), MIN_WORKING_SIZE)),
                         Image.Resampling.LANCZOS)
    out: List[int] = []
    for frac in CROP_LEVELS:
        variant = _crop(img, frac)
        out.append(phash(variant, hash_size))
        out.append(phash(ImageOps.mirror(variant), hash_size))
    for frac in PAD_LEVELS:
        variant = _pad(img, frac)
        out.append(phash(variant, hash_size))
        out.append(phash(ImageOps.mirror(variant), hash_size))
    return out


def distance(refs: Iterable[int], candidate: int) -> int:
    """Closest match across the reference set."""
    return min(hamming(r, candidate) for r in refs)


def describe(d: int, threshold: int = DEFAULT_THRESHOLD) -> str:
    """Plain-English reading of a distance, for people who don't count bits."""
    if d == 0:
        return "Identical copy"
    if d <= 16:
        return "Same picture, re-saved"
    if d <= 40:
        return "Same picture, resized or recoloured"
    if d <= threshold:
        return "Same picture, cropped or edited"
    return "Different picture"


def confidence(d: int, threshold: int = DEFAULT_THRESHOLD) -> float:
    """How certain the picture match is, 0..1. Drives the ring in the UI."""
    return max(0.0, min(1.0, 1 - d / threshold))
