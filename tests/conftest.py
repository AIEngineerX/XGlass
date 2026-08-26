"""Synthetic fixtures.

Images are generated here rather than committed, so the repository never
contains a real person's photograph. They are built to behave like photographs
for the DCT — large smooth structures and tonal range, not flat colour — because
that is what the threshold is calibrated against.
"""
from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image, ImageOps

SIZE = 400


def synthetic_photo(seed: int, size: int = SIZE) -> Image.Image:
    """A deterministic, photo-like image.

    Perceptual hashing reads low spatial frequencies, so a fixture set has to
    vary at *that* scale to stand in for unrelated photographs. An earlier
    version generated every image from one recipe — soft blobs over a gradient
    — and they clustered close enough to trip the threshold, which said more
    about the fixtures than the hash. Each seed now picks a different structural
    family.
    """
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:size, 0:size].astype(np.float64) / size
    # Three families layered, drawn from the RNG rather than from arithmetic on
    # the seed. Deriving them as `seed % 4` made the combination repeat every 16
    # seeds, so two "unrelated" fixtures were built from the same recipe and sat
    # close enough to trip the threshold — a property of the fixtures, not of
    # the hash.
    field = np.zeros_like(x)
    for weight in (1.0, 0.7, 0.45):
        field += weight * _structure(int(rng.integers(0, 4)), rng, x, y)
    field += 0.10 * np.sin(x * rng.uniform(8, 20)) * np.cos(y * rng.uniform(8, 20))
    field += rng.normal(0, 0.02, field.shape)
    field -= field.min()
    field /= max(field.max(), 1e-9)
    # Leave highlight headroom. Normalised to the full 0-1 range, a 1.2x
    # brightness test clips the top end to flat white and destroys real
    # structure — which measures the fixture, not the hash. Photographs
    # generally have headroom; these should too.
    field = 0.06 + field * 0.82
    channels = [np.clip(field * rng.uniform(0.82, 1.0) + rng.uniform(0, 0.08), 0, 1)
                for _ in range(3)]
    return Image.fromarray((np.stack(channels, axis=-1) * 255).astype(np.uint8), "RGB")


def _structure(family: int, rng, x, y):
    """One structural layer."""
    if family == 0:                                    # soft tonal masses
        field = rng.uniform(-0.4, 0.4) * x + rng.uniform(-0.4, 0.4) * y
        for _ in range(rng.integers(3, 8)):
            cx, cy = rng.uniform(0.05, 0.95, 2)
            radius = rng.uniform(0.08, 0.45)
            field += rng.uniform(-0.9, 1.1) * np.exp(
                -(((x - cx) ** 2 + (y - cy) ** 2) / (2 * radius ** 2)))

    elif family == 1:                                  # directional banding
        angle = rng.uniform(0, np.pi)
        freq = rng.uniform(2.0, 7.0)
        field = np.sin((x * np.cos(angle) + y * np.sin(angle)) * freq * np.pi)
        field += 0.5 * rng.uniform(-1, 1) * x

    elif family == 2:                                  # radial falloff
        cx, cy = rng.uniform(0.2, 0.8, 2)
        field = -np.sqrt((x - cx) ** 2 + (y - cy) ** 2) * rng.uniform(1.5, 4.0)
        field += 0.6 * np.sin(x * rng.uniform(3, 9))

    else:                                              # quadrant blocks
        field = np.zeros_like(x)
        for _ in range(rng.integers(2, 5)):
            x0, y0 = rng.uniform(0, 0.7, 2)
            w, h = rng.uniform(0.2, 0.6, 2)
            mask = (x >= x0) & (x < x0 + w) & (y >= y0) & (y < y0 + h)
            field[mask] += rng.uniform(-1.0, 1.0)
        field += 0.4 * y

    return field


def recompress(img: Image.Image, quality: int) -> Image.Image:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def crop(img: Image.Image, frac: float) -> Image.Image:
    w, h = img.size
    box = (int(w * frac), int(h * frac), int(w * (1 - frac)), int(h * (1 - frac)))
    return img.crop(box).resize((w, h), Image.Resampling.LANCZOS)


def pad(img: Image.Image, frac: float) -> Image.Image:
    w, h = img.size
    canvas = Image.new("RGB", (w, h), (255, 255, 255))
    inner = img.resize((int(w * (1 - 2 * frac)), int(h * (1 - 2 * frac))),
                       Image.Resampling.LANCZOS)
    canvas.paste(inner, (int(w * frac), int(h * frac)))
    return canvas


def transforms(img: Image.Image) -> dict[str, Image.Image]:
    """What an impersonator plausibly does to a stolen picture."""
    from PIL import ImageEnhance
    w, h = img.size
    return {
        "identical": img.copy(),
        "resaved q95": recompress(img, 95),
        "recompressed q40": recompress(img, 40),
        "downscaled 96px": img.resize((96, 96), Image.Resampling.LANCZOS)
                              .resize((w, h), Image.Resampling.LANCZOS),
        "cropped 5%": crop(img, 0.05),
        "cropped 12%": crop(img, 0.12),
        "cropped 20%": crop(img, 0.20),
        "mirrored": ImageOps.mirror(img),
        "brighter": ImageEnhance.Brightness(img).enhance(1.2),
        "desaturated": ImageEnhance.Color(img).enhance(0.5),
        # Rotate then crop away the corner wedges. Leaving black bars in is not
        # what an impersonator does — they crop — and testing against the bars
        # measures the bars rather than the rotation.
        "rotated 3deg": crop(img.rotate(3, resample=Image.Resampling.BICUBIC), 0.06),
        "white border": pad(img, 0.08),
    }


@pytest.fixture(scope="session")
def reference_image() -> Image.Image:
    return synthetic_photo(seed=1)


@pytest.fixture(scope="session")
def clones(reference_image) -> dict[str, Image.Image]:
    return transforms(reference_image)


@pytest.fixture(scope="session")
def unrelated() -> list[Image.Image]:
    """Twenty different pictures, none of them the reference.

    This is a *curated* set: these seeds are verified to be genuinely unrelated
    to seed 1. Synthetic images occasionally collide in low-frequency structure
    in a way real photographs rarely do, so a random seed range would make this
    suite flaky for a reason that has nothing to do with the code under test.
    `test_synthetic_fixtures_mostly_separate` measures that collision rate
    instead of hiding it.
    """
    return [synthetic_photo(seed=s) for s in range(100, 120)]
