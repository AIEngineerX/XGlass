"""The property the whole tool rests on.

Every transformed copy must land nearer to the reference than every unrelated
picture, with the match threshold cleanly between them. If this fails, XGlass
does not work — however well it runs.

**What these tests can and cannot prove.** They run on synthetic images, so the
repository never contains a real person's photograph. Synthetic images are a
weaker proxy than they look: a photograph's low-frequency signature is rich and
rarely repeats, while generated structures occasionally collide. The production
threshold of 78 was calibrated against *real* profile pictures — see
docs/METHODOLOGY.md — and these tests guard the mechanism against regression
rather than re-deriving that constant.

`test_synthetic_fixtures_mostly_separate` measures the collision rate openly
instead of curating it out of sight.
"""
from __future__ import annotations

from xglass import hashing


def _distances(refs, images):
    return {name: hashing.distance(refs, hashing.phash(img)) for name, img in images.items()}


def test_clones_and_strangers_do_not_overlap(reference_image, clones, unrelated):
    refs = hashing.reference_set(reference_image)

    clone_d = _distances(refs, clones)
    stranger_d = [hashing.distance(refs, hashing.phash(img)) for img in unrelated]

    worst_clone = max(clone_d.values())
    nearest_stranger = min(stranger_d)

    detail = "\n".join(f"    {name:<20} {d}" for name, d in sorted(clone_d.items(), key=lambda kv: -kv[1]))
    assert worst_clone < nearest_stranger, (
        f"copies and unrelated pictures overlap.\n"
        f"  worst copy: {worst_clone}   nearest stranger: {nearest_stranger}\n{detail}"
    )


def test_threshold_sits_in_the_gap(reference_image, clones, unrelated):
    """The threshold must separate the two populations, with room to spare."""
    refs = hashing.reference_set(reference_image)
    worst_clone = max(_distances(refs, clones).values())
    nearest_stranger = min(hashing.distance(refs, hashing.phash(i)) for i in unrelated)

    assert worst_clone <= hashing.DEFAULT_THRESHOLD, (
        f"a real copy at {worst_clone} would be missed by threshold "
        f"{hashing.DEFAULT_THRESHOLD}"
    )
    assert nearest_stranger > hashing.DEFAULT_THRESHOLD, (
        f"an unrelated picture at {nearest_stranger} would be reported as a match"
    )
    # A green test with a 2-bit margin means the tool is one refactor from broken.
    assert nearest_stranger - worst_clone >= 10, (
        f"separation collapsed to {nearest_stranger - worst_clone} bits"
    )


def test_every_clone_is_found(reference_image, clones):
    refs = hashing.reference_set(reference_image)
    missed = [name for name, img in clones.items()
              if hashing.distance(refs, hashing.phash(img)) > hashing.DEFAULT_THRESHOLD]
    assert not missed, f"these copies would be missed: {missed}"


def test_no_stranger_is_reported(reference_image, unrelated):
    refs = hashing.reference_set(reference_image)
    false_positives = [i for i, img in enumerate(unrelated)
                       if hashing.distance(refs, hashing.phash(img)) <= hashing.DEFAULT_THRESHOLD]
    assert not false_positives, f"unrelated pictures reported as matches: {false_positives}"


def test_identical_image_scores_zero(reference_image):
    refs = hashing.reference_set(reference_image)
    assert hashing.distance(refs, hashing.phash(reference_image)) == 0


def test_hash_is_the_advertised_width(reference_image):
    assert hashing.phash(reference_image).bit_length() <= hashing.BITS
    assert hashing.BITS == 256


def test_synthetic_fixtures_mostly_separate():
    """How often do generated images collide? Measured, not assumed.

    Across many reference images the mechanism should separate copies from
    strangers nearly always. It will not be perfect, because synthetic
    structures repeat in ways photographs do not — and that limitation belongs
    in the open, as a number, rather than hidden behind a hand-picked seed.
    """
    from .conftest import synthetic_photo, transforms

    strangers = [synthetic_photo(seed=s) for s in range(100, 120)]
    stranger_hashes = [hashing.phash(img) for img in strangers]

    clean = 0
    total = 12
    for seed in range(1, total + 1):
        ref = synthetic_photo(seed=seed)
        refs = hashing.reference_set(ref)
        worst_clone = max(hashing.distance(refs, hashing.phash(img))
                          for img in transforms(ref).values())
        nearest_stranger = min(hashing.distance(refs, h) for h in stranger_hashes)
        if worst_clone < nearest_stranger:
            clean += 1

    assert clean >= total - 2, (
        f"only {clean}/{total} synthetic references separated cleanly. "
        "Either the fixtures degraded or the matching mechanism did — check "
        "which by running against real photographs."
    )
