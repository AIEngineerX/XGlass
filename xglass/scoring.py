"""Turning signals into a verdict.

A picture match on its own is not fraud — plenty of people run a public
figure's photo as tribute. What separates an impersonator is how much of the
real account's *identity template* they reproduce (bio, link, display name,
handle shape) and what they add on top (lookalike domains, chat funnels,
"support" naming, a brand-new account).

Two deliberate choices, both forced by measurement:

* **Tiers, not a weighted average.** An early version averaged the picture
  match into a composite and ranked a confirmed impersonator below harmless
  name-lookalikes. A picture match must never be diluted.
* **Confidence and reach are separate.** A 36-follower clone can be the most
  certain fake and the least urgent one. Collapsing them hid both.

Every signal carries the sentence a person should read. The numeric weight is
kept for the JSON export and for tuning, and is never shown in the interface.
"""
from __future__ import annotations

import difflib
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .sources import Profile

FUNNEL_HOSTS = ("t.me", "telegram", "discord.gg", "wa.me", "whatsapp")
SUPPORT_WORDS = ("support", "helpdesk", "official", "admin", "verify", "customercare")
NEW_ACCOUNT_DAYS = 180
CLUSTER_MIN = 3

TIER_ORDER = ("IMPERSONATION", "LIKELY", "SUSPICIOUS", "USES_PICTURE")
TIER_LABEL = {
    "IMPERSONATION": "Impersonation",
    "LIKELY": "Likely impersonation",
    "SUSPICIOUS": "Suspicious",
    "USES_PICTURE": "Uses the picture",
}
TIER_MEANING = {
    "IMPERSONATION": "Reproduces the real account's identity in several places at once.",
    "LIKELY": "Strong signs of impersonation, worth reporting.",
    "SUSPICIOUS": "Uses the picture and points somewhere the real account does not.",
    "USES_PICTURE": "Uses the picture. Could be a fan or community account — unreviewed.",
}


@dataclass
class Signal:
    """One piece of evidence. `text` is what a person reads."""
    code: str
    text: str
    weight: int


@dataclass
class Verdict:
    profile: Profile
    distance: int
    match_note: str                       # "Identical copy", etc.
    match_confidence: float               # 0..1, drives the ring
    signals: List[Signal] = field(default_factory=list)
    cluster: Optional[str] = None
    cluster_size: int = 0

    @property
    def score(self) -> int:
        return sum(s.weight for s in self.signals)

    @property
    def tier(self) -> str:
        s = self.score
        if s >= 110:
            return "IMPERSONATION"
        if s >= 70:
            return "LIKELY"
        if s >= 45:
            return "SUSPICIOUS"
        return "USES_PICTURE"

    @property
    def tier_label(self) -> str:
        return TIER_LABEL[self.tier]

    @property
    def reach(self) -> int:
        return self.profile.followers

    @property
    def urgency(self) -> int:
        """Confidence x audience. Ranks what to deal with first."""
        return round(self.score * math.log10(max(self.reach, 10)))

    @property
    def evidence(self) -> List[str]:
        return [s.text for s in self.signals]


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).strip()


def _deglyph(text: str) -> str:
    out = (text or "").lower()
    for a, b in (("0", "o"), ("1", "l"), ("5", "s"), ("3", "e"), ("4", "a"),
                 ("_", ""), (".", ""), ("-", "")):
        out = out.replace(a, b)
    return out


def cluster_key(display_name: str) -> str:
    """Group accounts by identity, not by exact string.

    Emoji and a leading article must not split one identity in two: "The Silver
    Fox" and "Silver Fox" are the same squat. Word boundaries matter here —
    without them, stripping the article "a" turns "black" into "bl ck".
    """
    text = re.sub(r"[^\w ]", " ", (display_name or "").lower())
    text = re.sub(r"\b(the|a|an|official|real)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _identity_words(reference: Profile) -> List[str]:
    words = {reference.handle.lower()}
    for word in re.findall(r"[a-z0-9]+", (reference.name or "").lower()):
        if len(word) >= 4:
            words.add(word)
    joined = "".join(re.findall(r"[a-z]+", (reference.name or "").lower())[:2])
    if len(joined) >= 6:
        words.add(joined)
    return sorted(words)


def score(candidate: Profile, reference: Profile, distance: int,
          threshold: int) -> List[Signal]:
    """Signals for one candidate against the reference account."""
    signals: List[Signal] = [
        Signal("picture", "Uses this profile picture", 20)
    ]

    name = candidate.name or ""
    handle = candidate.handle

    # --- identity template: what they copied ---
    if re.search(rf"@?\b{re.escape(reference.handle)}\b", name, re.I):
        signals.append(Signal("name_is_handle",
                              "Display name is the real account's handle", 50))
    elif any(re.search(rf"\b{re.escape(w)}", name, re.I) for w in _identity_words(reference)):
        signals.append(Signal("name_claims", "Display name claims the identity", 15))

    ref_bio, cand_bio = _normalise(reference.bio), _normalise(candidate.bio)
    if ref_bio and cand_bio:
        ratio = difflib.SequenceMatcher(None, ref_bio, cand_bio).ratio()
        if ref_bio[:40] in cand_bio or ratio >= 0.90:
            signals.append(Signal("bio_verbatim", "Bio copied word-for-word", 40))
        elif ratio >= 0.70:
            signals.append(Signal("bio_near", "Bio closely copied", 18))

    ref_h, cand_h = _deglyph(reference.handle), _deglyph(handle)
    if handle.lower() != reference.handle.lower():
        if ref_h in cand_h or difflib.SequenceMatcher(None, ref_h, cand_h).ratio() >= 0.80:
            signals.append(Signal("homoglyph", "Handle is a lookalike of the real one", 35))

    # --- divergence: what they added ---
    link = (candidate.link or "").lower()
    ref_domain = (reference.link or "").lower()
    ref_root = re.sub(r"^www\.", "", ref_domain.split("/")[0]) if ref_domain else ""

    if link:
        if ref_root and ref_root in link:
            signals.append(Signal("real_link", "Links to the real account's website", 25))
        elif any(w in link.replace(" ", "") for w in _identity_words(reference)):
            signals.append(Signal("brandjack",
                                  f"Links to a lookalike domain: {candidate.link}", 35))
        elif any(host in link for host in FUNNEL_HOSTS):
            signals.append(Signal("funnel",
                                  f"Funnels to a chat app: {candidate.link}", 20))

    if any(word in f"{handle} {name}".lower() for word in SUPPORT_WORDS):
        signals.append(Signal("support_pose",
                              "Poses as an official or support account", 30))

    age = candidate.age_days
    if age is not None and age < NEW_ACCOUNT_DAYS:
        signals.append(Signal("new_account", f"Account created {age} days ago", 15))

    running = sum(s.weight for s in signals)
    if candidate.followers < 1000 and running >= 40:
        signals.append(Signal("low_reach_claim",
                              "Few followers, but claims the identity", 10))

    return signals


def apply_clusters(verdicts: Sequence[Verdict]) -> None:
    """Flag accounts that share a display name *and* the stolen picture.

    Scored one at a time, a coordinated network reads as a set of harmless fan
    accounts. The pattern only exists between candidates, so it has to be
    looked for there.
    """
    groups: Dict[str, List[Verdict]] = defaultdict(list)
    for verdict in verdicts:
        groups[cluster_key(verdict.profile.name)].append(verdict)

    for key, members in groups.items():
        if not key or len(members) < CLUSTER_MIN:
            continue
        for verdict in members:
            verdict.cluster = key
            verdict.cluster_size = len(members)
            verdict.signals.append(Signal(
                "cluster",
                f"One of {len(members)} accounts sharing this name and picture",
                20,
            ))


def clusters(verdicts: Sequence[Verdict]) -> List[dict]:
    """Cluster summaries, largest first, for the report."""
    groups: Dict[str, List[Verdict]] = defaultdict(list)
    for verdict in verdicts:
        if verdict.cluster:
            groups[verdict.cluster].append(verdict)
    out = [
        {
            "name": key.title(),
            "members": sorted(members, key=lambda v: -v.reach),
            "reach": sum(v.reach for v in members),
        }
        for key, members in groups.items()
    ]
    return sorted(out, key=lambda c: -len(c["members"]))
