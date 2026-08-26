"""Name-space enumeration.

The patterns tested here are the ones real impersonators used, generalised to a
fictional handle. Each was added because an earlier version missed it.
"""
from __future__ import annotations

from xglass import discovery

HANDLE = "realuser07"
NAME = "Silver Fox"


def _lower(handles):
    return [h.lower() for h in handles]


def test_the_target_is_never_a_candidate():
    out = _lower(discovery.permutations(HANDLE, NAME, limit=600))
    assert HANDLE.lower() not in out


def test_homoglyph_spellings_are_generated():
    out = _lower(discovery.permutations(HANDLE, NAME, limit=600))
    # 0 <-> o and 1 <-> l are the substitutions that actually get used
    assert "realusero7" in out
    assert "rea1user07" in out


def test_separator_insertions_are_generated():
    out = _lower(discovery.permutations(HANDLE, NAME, limit=600))
    assert "realuser_07" in out


def test_stems_are_enumerated_not_just_the_whole_handle():
    """Real impersonators built on the handle minus its last character.

    Note the 15-character ceiling: "realuser0" + "support" is 16 and is
    correctly rejected, so this asserts on affixes that actually fit.
    """
    out = _lower(discovery.permutations(HANDLE, NAME, limit=900))
    assert "realuser0hq" in out, "stem + affix missing"
    assert "realuser042" in out, "stem + digits missing"


def test_stem_affixes_respect_the_length_ceiling():
    """A short handle leaves room for the longer affixes."""
    out = _lower(discovery.permutations("foxuser0", "Silver Fox", limit=900))
    assert "foxuser0support" in out          # 15 characters exactly


def test_homoglyph_and_separator_combine():
    out = _lower(discovery.permutations(HANDLE, NAME, limit=900))
    assert "realusero_7" in out


def test_display_name_is_squatted_as_one_token():
    out = _lower(discovery.permutations(HANDLE, NAME, limit=900))
    assert "silverfox" in out
    assert "silver" in out


def test_nothing_generated_is_an_invalid_handle():
    for candidate in discovery.permutations(HANDLE, NAME, limit=900):
        assert 1 <= len(candidate) <= 15, candidate
        assert candidate.replace("_", "").isalnum(), candidate


def test_candidates_are_unique_case_insensitively():
    """X handles are case-insensitive, so two spellings are one account."""
    out = _lower(discovery.permutations(HANDLE, NAME, limit=900))
    assert len(out) == len(set(out))


def test_limit_is_respected():
    for limit in (10, 50, 200):
        assert len(discovery.permutations(HANDLE, NAME, limit=limit)) <= limit


def test_supplied_handles_come_first():
    """Observed handles beat guessed ones — they cost nothing and are real."""
    out = discovery.permutations(HANDLE, NAME, limit=50, extra=["knownfake1", "knownfake2"])
    assert out[:2] == ["knownfake1", "knownfake2"]


def test_ordering_puts_the_obvious_squats_early():
    """A truncated scan must still find the valuable ones."""
    out = _lower(discovery.permutations(HANDLE, NAME, limit=60))
    assert "silverfox" in out, "the bare identity word should appear in the first 60"


def test_stems_helper():
    assert discovery.stems("realuser07")[0] == "realuser07"
    assert "realuser0" in discovery.stems("realuser07")
    assert "realuser" in discovery.stems("realuser07")


def test_short_handles_do_not_explode_or_crash():
    for handle in ("ab", "a", "xy1"):
        out = discovery.permutations(handle, "", limit=100)
        assert all(1 <= len(c) <= 15 for c in out)
