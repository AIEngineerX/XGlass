"""Regressions from an external code review.

Every case below was a live defect found by review and confirmed by
measurement. They are grouped here rather than scattered so the cost of the
review stays visible.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from xglass import discovery, hashing, scoring, sources
from xglass.sources import SourceError, UnsafeURL, Profile


def profile(handle, name="", bio="", link="", followers=1000, days=900, bio_urls=()):
    return Profile(handle=handle, name=name, bio=bio, link=link, followers=followers,
                   bio_urls=tuple(bio_urls),
                   joined=datetime.now(timezone.utc) - timedelta(days=days))


REFERENCE = profile("realuser07", name="Silver Fox",
                    bio="coldest fox breathing", link="silverfox.example",
                    followers=1_300_000)


def codes(candidate, distance=0):
    return {s.code for s in scoring.score(candidate, REFERENCE, distance, 78)}


# --- SSRF: the allowlist checked host but not port or path ------------------

def test_a_non_standard_port_on_an_allowed_host_is_refused():
    with pytest.raises(UnsafeURL):
        sources._check_host("https://pbs.twimg.com:8443/profile_images/x.jpg")


def test_an_arbitrary_path_on_the_cdn_is_refused():
    """A manipulated avatar URL must not be able to pull any object."""
    with pytest.raises(UnsafeURL):
        sources._check_host("https://pbs.twimg.com/some/other/object.bin")


def test_a_profile_image_path_is_allowed():
    sources._check_host("https://pbs.twimg.com/profile_images/1/x_400x400.jpg")


def test_a_malformed_port_does_not_crash_the_check():
    with pytest.raises(UnsafeURL):
        sources._check_host("https://pbs.twimg.com:notaport/profile_images/x.jpg")


# --- avatar sizing ----------------------------------------------------------

@pytest.mark.parametrize("url,expected", [
    ("https://pbs.twimg.com/profile_images/1/a_normal.jpg", "_400x400"),
    ("https://pbs.twimg.com/profile_images/1/a_bigger.jpg", "_400x400"),
    ("https://pbs.twimg.com/profile_images/1/a_200x200.jpg", "_400x400"),
    ("https://pbs.twimg.com/profile_images/1/a_48x48.png", "_400x400"),
])
def test_every_small_avatar_variant_is_upgraded(url, expected):
    """Only three suffixes were rewritten, so _200x200 was hashed at 200px."""
    assert expected in sources.full_size(url)


# --- substring matching that should have been token or host matching --------

def test_a_name_that_merely_starts_with_an_identity_word_is_not_a_claim():
    assert "name_claims" not in codes(profile("smith", name="Silversmith Co"))


def test_the_actual_identity_word_still_counts():
    assert "name_claims" in codes(profile("someone", name="Silver Fox Fan"))


def test_an_identity_word_in_a_url_path_is_not_a_lookalike_domain():
    """github.com/<name> is someone linking their own repo, not a brandjack."""
    assert "brandjack" not in codes(profile("a", name="x", link="github.com/realuser07"))


def test_an_identity_word_inside_a_domain_label_is_a_lookalike():
    assert "brandjack" in codes(profile("a", name="x", link="silverfoxairdrop.example"))


def test_a_chat_app_name_in_a_path_is_not_a_funnel():
    assert "funnel" not in codes(profile("a", name="x", link="example.com/telegram-guide"))


def test_an_actual_chat_host_is_a_funnel():
    assert "funnel" in codes(profile("a", name="x", link="t.me/somechannel"))


def test_a_funnel_in_the_bio_is_found():
    """Impersonators put the funnel in the bio far more often than the website
    field, which was the only place being scored."""
    assert "funnel" in codes(profile("a", name="x", bio_urls=("t.me/somechannel",)))


def test_official_in_a_fan_club_name_is_not_posing_as_support():
    assert "support_pose" not in codes(profile("fanclub", name="Fan Club Page"))


def test_a_support_account_still_trips_it():
    assert "support_pose" in codes(profile("sfsupport", name="Silver Fox Support"))


def test_verify_as_part_of_a_longer_word_is_not_a_pose():
    assert "support_pose" not in codes(profile("verifynow", name="Some Person"))


# --- the picture match is evidence, and its strength matters ----------------

def test_a_weak_picture_match_scores_lower_than_an_exact_one():
    """Both were weighted identically, so a borderline match on a flat avatar
    carried the same weight as a bit-for-bit clone."""
    exact = sum(s.weight for s in scoring.score(profile("a"), REFERENCE, 0, 78))
    weak = sum(s.weight for s in scoring.score(profile("a"), REFERENCE, 70, 78))
    assert weak < exact


def test_a_weak_match_alone_cannot_reach_an_accusing_tier():
    verdict = scoring.Verdict(
        profile=profile("a", name="Unrelated"), distance=76,
        match_note="Same picture, cropped or edited", match_confidence=0.03,
        signals=scoring.score(profile("a", name="Unrelated"), REFERENCE, 76, 78))
    assert verdict.tier == "USES_PICTURE"


# --- short reference handles ------------------------------------------------

def test_a_very_short_handle_does_not_match_every_display_name():
    """A one- or two-character handle appears as a token in ordinary names."""
    short_ref = profile("x", name="Ex", link="ex.example")
    hits = scoring.score(profile("someone", name="X marks the spot"), short_ref, 0, 78)
    assert "name_is_handle" not in {s.code for s in hits}


# --- clustering across lookalike characters ---------------------------------

def test_a_cyrillic_lookalike_name_clusters_with_the_latin_one():
    """A display name can be any Unicode, so a Cyrillic S would otherwise form
    its own cluster and sit unflagged beside the real one."""
    assert scoring.cluster_key("Ѕilver Fox") == scoring.cluster_key("Silver Fox")


def test_accents_fold_for_clustering():
    assert scoring.cluster_key("Sílver Fóx") == scoring.cluster_key("Silver Fox")


# --- discovery patterns that were never generated ---------------------------

def _candidates(handle, name="Silver Fox", limit=2000):
    return [h.lower() for h in discovery.permutations(handle, name, limit=limit)]


def test_multi_character_lookalikes_are_generated():
    """rn reads as m at avatar size; a 1:1 table cannot express it."""
    out = _candidates("modernuser")
    assert any(c in out for c in ("rnodernuser", "modemuser"))


def test_underscore_removal_as_well_as_insertion():
    assert "realuser" in _candidates("real_user", name="Real User")


def test_interior_typos_are_generated():
    """Stems only ever chop the tail, so an interior slip was never covered."""
    out = _candidates("realuser07")
    assert "realuse07" in out          # deletion
    assert "realusre07" in out         # transposition


def test_long_handles_still_get_official_and_support_variants():
    """Appending to a 15-character handle produces nothing, so exactly the
    established accounts worth impersonating were left uncovered."""
    out = _candidates("averylonghandle", name="Long Handle")
    assert any(c.endswith("support") for c in out)
    assert any(c.endswith("official") for c in out)


def test_region_and_product_tails_are_generated():
    out = _candidates("realuser07")
    assert "realuser0us" in out or "realuser07us" in out


# --- the reference set stays deliberately small -----------------------------

def test_the_reference_set_did_not_quietly_grow():
    """Every added variant is another surface an unrelated image can match.
    Two extensions were measured and rejected — see hashing.py."""
    from .conftest import synthetic_photo
    assert len(hashing.reference_set(synthetic_photo(1))) == 14
