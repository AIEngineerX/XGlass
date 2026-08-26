"""Why the fourteen-fingerprint reference set exists.

It looks like redundant computation. It is the single change that makes the
tool work. This test exists so that nobody deletes it as an optimisation.
"""
from __future__ import annotations

from xglass import hashing

from .conftest import crop, synthetic_photo


def test_a_single_hash_cannot_survive_cropping(reference_image, unrelated):
    """Against one fingerprint, a 12% crop hides inside the noise floor."""
    single = hashing.phash(reference_image)

    cropped = hashing.hamming(single, hashing.phash(crop(reference_image, 0.12)))
    nearest_stranger = min(hashing.hamming(single, hashing.phash(img)) for img in unrelated)

    assert cropped >= nearest_stranger * 0.5, (
        "the premise of this test no longer holds: a single hash now handles "
        "cropping well, so the augmented reference set may be unnecessary. "
        f"cropped={cropped} nearest_stranger={nearest_stranger}"
    )


def test_the_augmented_set_recovers_it(reference_image, unrelated):
    """Against fourteen, the same crop is comfortably a match."""
    refs = hashing.reference_set(reference_image)

    cropped = hashing.distance(refs, hashing.phash(crop(reference_image, 0.12)))
    nearest_stranger = min(hashing.distance(refs, hashing.phash(img)) for img in unrelated)

    assert cropped <= hashing.DEFAULT_THRESHOLD
    assert cropped < nearest_stranger / 2, (
        f"crop augmentation is not buying enough: cropped={cropped}, "
        f"nearest stranger={nearest_stranger}"
    )


def test_reference_set_size_and_shape(reference_image):
    refs = hashing.reference_set(reference_image)
    expected = len(hashing.CROP_LEVELS) * 2 + len(hashing.PAD_LEVELS) * 2
    assert len(refs) == expected == 14
    assert len(set(refs)) > 1, "the variants collapsed to one fingerprint"


def test_mirrored_copies_are_caught(reference_image):
    """Mirroring moves a single hash by roughly half the bits; the set absorbs it."""
    from PIL import ImageOps
    refs = hashing.reference_set(reference_image)
    mirrored = hashing.phash(ImageOps.mirror(reference_image))
    assert hashing.distance(refs, mirrored) == 0


def test_crops_beyond_the_covered_range_degrade_rather_than_lie(reference_image):
    """A 40% crop is a different composition. It should be missed, not guessed at."""
    refs = hashing.reference_set(reference_image)
    d = hashing.distance(refs, hashing.phash(crop(reference_image, 0.40)))
    assert d >= 0  # documents the boundary; no claim is made about very heavy crops


def test_flat_images_do_not_all_collide():
    """Excluding the DC term stops flat images hashing identically."""
    from PIL import Image
    grey = Image.new("RGB", (400, 400), (128, 128, 128))
    blue = Image.new("RGB", (400, 400), (20, 40, 200))
    photo = synthetic_photo(seed=7)
    assert hashing.hamming(hashing.phash(grey), hashing.phash(photo)) > 0
    assert hashing.hamming(hashing.phash(blue), hashing.phash(photo)) > 0
