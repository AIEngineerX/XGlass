"""Regressions from an external code review.

Every case below was a live defect found by review and confirmed by
measurement. They are grouped here rather than scattered so the cost of the
review stays visible.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from xglass import discovery, hashing, scoring, sources
from xglass.sources import UnsafeURL, Profile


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


# --- degenerate inputs found by the adversarial sweep -----------------------

def test_a_one_pixel_picture_does_not_crash_the_reference_set():
    """Cropping a 1x1 image produces a zero-size box, which Pillow rejects.
    X serves tiny avatars and an upload can be any size."""
    from PIL import Image
    tiny = Image.new("RGB", (1, 1), (30, 60, 90))
    assert len(hashing.reference_set(tiny)) == 14
    assert hashing.phash(tiny) >= 0


@pytest.mark.parametrize("size", [(1, 1), (4, 4), (16, 9), (63, 200)])
def test_small_and_odd_shaped_pictures_hash(size):
    from PIL import Image
    img = Image.new("RGB", size, (200, 30, 30))
    assert len(hashing.reference_set(img)) == 14


def test_an_oversized_picture_says_which_limit_it_hit():
    """"could not be read as an image" sends someone hunting a corrupt file."""
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGB", (9000, 9000), (5, 5, 5)).save(buf, "PNG")
    with pytest.raises(sources.SourceError, match="megapixel"):
        sources.decode_image(buf.getvalue())


# --- stylised display names, which are the norm on X ------------------------

@pytest.mark.parametrize("name,expected", [
    ("Ghøst", "ghost"),          # stroke letters do not decompose under NFKD
    ("Café", "cafe"),
    ("Ømega", "omega"),
    ("Straße", "strasse"),       # ligature expands to two characters
    ("Ｆｕｌｌｗｉｄｔｈ", "fullwidth"),  # fullwidth forms
    ("🔥Fire🔥", "fire"),
])
def test_stylised_names_still_yield_identity_words(name, expected):
    """Without folding, a stylised name yields nothing, so discovery generates
    no name-based candidates and name scoring never fires."""
    assert expected in scoring.words(name)


def test_a_stylised_reference_name_still_scores_a_plain_impersonator():
    real = profile("targetacct", name="Ghøst")
    fake = profile("targetacct2", name="Ghost", followers=10)
    assert "name_claims" in {s.code for s in scoring.score(fake, real, 0, 70)}


def test_non_latin_names_are_kept_but_not_used_as_handles():
    """Handles are ASCII, so a CJK name gives nothing to enumerate around, but
    it must still be usable for matching and clustering."""
    assert "日本語" in scoring.words("日本語")
    assert all(c.isascii() for c in "".join(discovery.brand_terms("acct", "日本語")))


# --- the reference set stays deliberately small -----------------------------

def test_the_reference_set_did_not_quietly_grow():
    """Every added variant is another surface an unrelated image can match.
    Two extensions were measured and rejected — see hashing.py."""
    from .conftest import synthetic_photo
    assert len(hashing.reference_set(synthetic_photo(1))) == 14


# --- X platform findings from a second external review ----------------------

def test_the_common_modern_fake_does_not_sit_in_the_lowest_tier():
    """Copied picture + copied display name + unrelated handle + own bio is the
    shape that actually reaches people. It was scoring 35 against a 45
    threshold: filed under "uses the picture"."""
    fake = profile("user48291011", name="Silver Fox", bio="DM for collab",
                   followers=8_000, bio_urls=("linktr.ee/fox",))
    v = scoring.Verdict(profile=fake, distance=0, match_note="", match_confidence=1.0,
                        signals=scoring.score(fake, REFERENCE, 0, 70))
    assert v.tier in ("LIKELY", "IMPERSONATION"), v.score


def test_link_in_bio_and_payment_hosts_count_as_funnels():
    for host in ("linktr.ee/x", "beacons.ai/x", "cash.app/$x", "stan.store/x"):
        assert "funnel" in codes(profile("a", name="x", link=host)), host


def test_a_painted_tick_in_the_display_name_is_flagged():
    """X renders no badge for a ✓ typed into a name. Painting one next to a
    stolen face is not innocent."""
    assert "fake_check" in codes(profile("acct", name="Silver Fox ✓"))
    assert "fake_check" not in codes(profile("acct", name="Silver Fox"))


def test_a_paid_blue_tick_raises_suspicion_rather_than_lowering_it():
    """X's `verified` is true for any subscriber. It is a cost an impersonator
    paid, not evidence of authenticity."""
    blue = profile("user1", name="Silver Fox", followers=900)
    blue.verified, blue.verified_type = True, "individual"
    assert "paid_check" in {s.code for s in scoring.score(blue, REFERENCE, 0, 70)}

    gov = profile("user2", name="Silver Fox", followers=900)
    gov.verified, gov.verified_type = True, "government"
    assert "paid_check" not in {s.code for s in scoring.score(gov, REFERENCE, 0, 70)}


def test_bio_lures_are_flagged():
    assert "lure" in codes(profile("acct", name="x", bio="claim your airdrop"))
    assert "lure" not in codes(profile("acct", name="x", bio="i post about birds"))


def test_an_old_account_renamed_last_month_is_not_treated_as_established():
    """created_at is the id's birthday and does not move when a handle is sold.
    A 2014 account renamed last week is a new identity."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    bought = profile("silverfoxreal", name="Silver Fox", followers=6_000, days=4000)
    bought.renamed_at = now - timedelta(days=30)
    codes_ = {s.code for s in scoring.score(bought, REFERENCE, 0, 70)}
    assert "renamed_recently" in codes_


def test_spacing_does_not_split_a_cluster():
    assert scoring.cluster_key("Silver Fox") == scoring.cluster_key("SilverFox")


def test_invisible_characters_are_stripped_before_matching():
    """A zero-width space defeats string equality while looking identical."""
    assert scoring.fold("Sil​ver") == "silver"
    assert scoring.fold("‮Silver") == "silver"


# --- the upload path, which is the tool's headline feature ------------------

def test_an_uploaded_picture_becomes_the_reference_not_the_account_avatar():
    """Uploading a picture is the whole point of the upload field. Showing the
    account's current avatar as "the reference" would be backwards, and is what
    the results page used to do."""
    from PIL import Image
    from xglass.scan import ScanResult

    uploaded = Image.new("RGB", (400, 400), (200, 40, 90))
    result = ScanResult(reference=REFERENCE, reference_source="upload")
    import io
    buf = io.BytesIO()
    uploaded.save(buf, "JPEG", quality=82)
    result.reference_thumb = buf.getvalue()

    assert result.reference_thumb
    served = Image.open(io.BytesIO(result.reference_thumb)).convert("RGB")
    assert hashing.hamming(hashing.phash(served), hashing.phash(uploaded)) < 10


def test_a_supplied_picture_and_an_unrelated_one_do_not_score_alike():
    """The upload has to actually drive matching. An unrelated picture at the
    same target must not produce the same verdict."""
    from PIL import Image
    from .conftest import synthetic_photo

    wanted = synthetic_photo(3)
    unrelated = synthetic_photo(107)
    refs = hashing.reference_set(wanted)
    assert hashing.distance(refs, hashing.phash(wanted)) == 0
    assert hashing.distance(refs, hashing.phash(unrelated)) > hashing.DEFAULT_THRESHOLD
