"""Scoring, tiers and clusters.

Several of these lock in defects that were found by measurement and fixed. They
are regressions, not hypotheticals.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from xglass import scoring
from xglass.hashing import DEFAULT_THRESHOLD
from xglass.sources import Profile


def profile(handle, name="", bio="", link="", followers=1000, days_old=900, verified=False):
    return Profile(
        handle=handle, name=name, bio=bio, link=link, followers=followers,
        joined=datetime.now(timezone.utc) - timedelta(days=days_old),
        verified=verified, avatar_url="https://pbs.twimg.com/x_400x400.jpg",
    )


REFERENCE = profile(
    "realuser07", name="Silver Fox", bio="coldest fox breathing | @somebrand",
    link="silverfox.example", followers=1_300_000,
)


def verdict(candidate, distance=0):
    return scoring.Verdict(
        profile=candidate, distance=distance, match_note="Identical copy",
        match_confidence=1.0,
        signals=scoring.score(candidate, REFERENCE, distance, DEFAULT_THRESHOLD),
    )


def codes(v):
    return {s.code for s in v.signals}


# --- the identity template -------------------------------------------------

def test_display_name_that_is_the_real_handle_is_near_conclusive():
    v = verdict(profile("randomstring9", name="@realuser07", followers=57))
    assert "name_is_handle" in codes(v)
    assert v.tier in ("IMPERSONATION", "LIKELY")


def test_bio_copied_word_for_word_is_caught():
    v = verdict(profile("realuser0x", name="Silver Fox",
                        bio="coldest fox breathing | @somebrand"))
    assert "bio_verbatim" in codes(v)


def test_lookalike_handle_is_caught():
    v = verdict(profile("realusero7", name="Silver Fox"))
    assert "homoglyph" in codes(v)


def test_a_plain_copy_with_nothing_else_stays_in_the_lowest_tier():
    """Using a picture is not fraud. This must not be accused."""
    v = verdict(profile("someonelse", name="Unrelated Person", followers=9000))
    assert codes(v) == {"picture"}
    assert v.tier == "USES_PICTURE"


# --- divergence: what they add --------------------------------------------

def test_a_lookalike_domain_counts_against_them():
    """An earlier version scored this as innocent because it wasn't a copy."""
    v = verdict(profile("foxfan22", name="Silver Fox", link="silverfoxairdrop.example",
                        followers=21_000))
    assert "brandjack" in codes(v)


def test_a_chat_funnel_is_flagged():
    v = verdict(profile("foxdaily", name="Silver Fox", link="t.me/somechannel"))
    assert "funnel" in codes(v)


def test_posing_as_support_is_flagged():
    v = verdict(profile("realuser0support", name="Silver Fox Support", followers=76))
    assert "support_pose" in codes(v)


def test_a_brand_new_account_is_flagged():
    v = verdict(profile("realuser042", name="Silver Fox", days_old=17, followers=51))
    assert "new_account" in codes(v)


# --- the regression that forced tiers --------------------------------------

def test_a_confirmed_impersonator_outranks_a_bare_lookalike():
    """The defect: averaging ranked a real impersonator below harmless accounts."""
    impersonator = verdict(profile(
        "realusero_7", name="Silver Fox", bio="coldest fox breathing | @somebrand",
        link="silverfox.example", followers=36, days_old=40))
    bystander = verdict(profile("foxpictures", name="Fox Pictures", followers=140_000))

    assert impersonator.score > bystander.score
    assert scoring.TIER_ORDER.index(impersonator.tier) < scoring.TIER_ORDER.index(bystander.tier)


def test_reach_changes_the_ordering_at_equal_confidence():
    """Two accounts, identical signals, different audiences.

    Confidence must not move; urgency must. This is the whole reason the two
    are reported separately.
    """
    # Both above the low-follower threshold, so the signal sets are identical
    # and only reach differs.
    tiny = verdict(profile("foxacct1", name="Silver Fox", link="t.me/a", followers=5_000))
    huge = verdict(profile("foxacct2", name="Silver Fox", link="t.me/b", followers=400_000))

    assert tiny.score == huge.score
    assert tiny.tier == huge.tier
    assert huge.urgency > tiny.urgency


def test_a_certain_small_fake_still_outranks_a_vague_large_one_on_confidence():
    """Certainty and reach can disagree, and the tool must report both."""
    certain_but_tiny = verdict(profile(
        "realuser_07", name="Silver Fox", bio="coldest fox breathing | @somebrand",
        link="silverfox.example", followers=36, days_old=20))
    vague_but_huge = verdict(profile("foxfan", name="Silver Fox", followers=500_000))

    assert certain_but_tiny.score > vague_but_huge.score
    assert certain_but_tiny.tier == "IMPERSONATION"
    # The large account wears the name and the face without declaring itself a
    # fan page, which is suspicious on its own, but it copies nothing else.
    assert vague_but_huge.tier == "SUSPICIOUS"
    # Reach is reported separately precisely so a reader can weigh this.
    assert vague_but_huge.reach > certain_but_tiny.reach


def test_declaring_yourself_a_fan_page_is_treated_as_declaring_it():
    """Using the picture and the name is what a fan page does. Hiding it is
    what an impersonator does."""
    fan = verdict(profile("someacct", name="Silver Fox Fan Page", followers=4_000))
    hidden = verdict(profile("someacct2", name="Silver Fox", followers=4_000))
    assert "tribute" in codes(fan)
    assert "wears_both" not in codes(fan)
    assert "wears_both" in codes(hidden)
    assert fan.score < hidden.score


def test_tribute_wording_only_counts_in_the_display_name():
    """Any mitigation is an evasion route. "fan" in a handle costs an
    impersonator nothing; in the display name it undermines the fake."""
    sneaky = verdict(profile("silverfoxfan99", name="Silver Fox", followers=4_000))
    assert "tribute" not in codes(sneaky)
    assert "wears_both" in codes(sneaky)


# --- clusters --------------------------------------------------------------

def test_a_shared_name_across_several_accounts_is_a_cluster():
    members = [verdict(profile(f"foxacct{i}", name="Silver Fox", followers=10_000))
               for i in range(5)]
    scoring.apply_clusters(members)
    assert all(v.cluster_size == 5 for v in members)
    assert all("cluster" in codes(v) for v in members)


def test_a_pair_clusters_but_only_nudges():
    """Pairs are the common case, so they count — but a pair is a hint and
    five is a network, so the weight scales."""
    pair = [verdict(profile(f"foxacct{i}", name="Silver Fox")) for i in range(2)]
    scoring.apply_clusters(pair)
    pair_weight = next(s.weight for s in pair[0].signals if s.code == "cluster")

    network = [verdict(profile(f"foxnet{i}", name="Grey Wolf")) for i in range(5)]
    scoring.apply_clusters(network)
    net_weight = next(s.weight for s in network[0].signals if s.code == "cluster")

    assert pair_weight < net_weight


def test_a_lone_account_is_not_a_cluster():
    solo = [verdict(profile("foxacct", name="Silver Fox"))]
    scoring.apply_clusters(solo)
    assert solo[0].cluster is None


def test_articles_and_emoji_do_not_split_a_cluster():
    """"The Silver Fox" and "Silver Fox 🦊" are one squat, not two."""
    assert scoring.cluster_key("The Silver Fox") == scoring.cluster_key("Silver Fox 🦊")


def test_stripping_articles_uses_word_boundaries():
    """Without them, removing "a" turns "black" into "bl ck" and clusters split."""
    assert scoring.cluster_key("Black Bear") == scoring.cluster_key("The Black Bear")
    assert "bl ck" not in scoring.cluster_key("Black Bear")


# --- presentation ----------------------------------------------------------

def test_every_signal_carries_a_readable_sentence():
    v = verdict(profile("realusero7", name="@realuser07",
                        bio="coldest fox breathing | @somebrand",
                        link="t.me/x", followers=12, days_old=5))
    for signal in v.signals:
        assert signal.text and signal.text[0].isupper(), signal
        assert str(signal.weight) not in signal.text, (
            f"a weight leaked into interface copy: {signal.text!r}")


def test_tier_labels_are_defined_for_every_tier():
    for tier in scoring.TIER_ORDER:
        assert scoring.TIER_LABEL[tier]
        assert scoring.TIER_MEANING[tier]
