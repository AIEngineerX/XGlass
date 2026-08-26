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
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence
from urllib.parse import urlparse

from .sources import Profile

# Matched against parsed hosts, never as substrings. "telegram" as a substring
# flags example.com/telegram-guide, which is a blog post, not a funnel.
FUNNEL_HOSTS = frozenset({
    "t.me", "telegram.me", "telegram.org", "discord.gg", "discord.com",
    "wa.me", "whatsapp.com", "chat.whatsapp.com",
})
# Matched against whole tokens. As substrings, "verify" flags @verifynow and
# "official" flags every "Official Fan Club" on the platform.
SUPPORT_WORDS = frozenset({
    "support", "helpdesk", "help", "admin", "verify", "verification",
    "customercare", "care", "service", "official",
})
NEW_ACCOUNT_DAYS = 180
# Two accounts sharing a display name and a stolen picture is already a
# pattern, and pairs are the common case. The bonus scales with size so a pair
# nudges rather than convicts.
CLUSTER_MIN = 2
STRONG_MATCH_BITS = 40           # at or under this, the picture match is solid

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


# Non-Latin characters that render almost identically to Latin ones. A display
# name can contain any Unicode, so "Ѕilver Fox" with a Cyrillic Ѕ would
# otherwise form its own cluster and hide alongside the real one.
CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y",
    "ѕ": "s", "і": "i", "ј": "j", "к": "k", "м": "m", "н": "h", "т": "t",
    "в": "b", "ԁ": "d", "ɡ": "g", "ν": "v", "ο": "o", "α": "a", "ρ": "p",
    "τ": "t", "υ": "u", "ι": "i", "κ": "k", "ϲ": "c", "ѐ": "e",
})


def fold(text: str) -> str:
    """Normalise away accents and Latin-lookalike characters."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.lower().translate(CONFUSABLES)


def cluster_key(display_name: str) -> str:
    """Group accounts by identity, not by exact string.

    Emoji and a leading article must not split one identity in two: "The Silver
    Fox" and "Silver Fox" are the same squat. Nor should a Cyrillic lookalike
    character. Word boundaries matter in the article stripping — without them,
    removing "a" turns "black" into "bl ck".
    """
    text = re.sub(r"[^\w ]", " ", fold(display_name), flags=re.UNICODE)
    text = re.sub(r"\b(the|a|an|official|real)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _hosts(*urls: str) -> set:
    """Registered hosts from assorted link shapes, lowercased, www stripped."""
    out = set()
    for url in urls:
        for candidate in ([url] if isinstance(url, str) else list(url)):
            if not candidate:
                continue
            text = candidate.strip()
            if "://" not in text:
                text = "https://" + text
            host = (urlparse(text).hostname or "").lower()
            if host.startswith("www."):
                host = host[4:]
            if host:
                out.add(host)
    return out


def _tokens(text: str) -> set:
    return set(re.findall(r"[a-z0-9]+", fold(text)))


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
    # How well the pictures match is itself evidence. A bit-for-bit clone and a
    # borderline 77-bit match are not the same claim, and weighting them
    # identically let weak matches on flat avatars climb the tiers.
    if distance <= STRONG_MATCH_BITS:
        signals: List[Signal] = [Signal("picture", "Uses this profile picture", 20)]
    else:
        signals = [Signal("picture_weak",
                          "Uses a close variant of this profile picture", 10)]

    name = candidate.name or ""
    handle = candidate.handle
    name_tokens = _tokens(name)

    # --- identity template: what they copied ---
    ref_handle = reference.handle.lower()
    # Guard short handles: a one- or two-character handle appears as a token in
    # ordinary display names constantly.
    if len(ref_handle) >= 4 and ref_handle in name_tokens:
        signals.append(Signal("name_is_handle",
                              "Display name is the real account's handle", 50))
    elif name_tokens & set(_identity_words(reference)):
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
    # Hosts, not substrings, and the bio as well as the website field — a
    # funnel is usually in the bio. Matching on the raw string flagged
    # github.com/<name> as a lookalike domain and any /telegram-guide path as
    # a chat funnel.
    ref_hosts = _hosts(reference.link)
    cand_hosts = _hosts(candidate.link, candidate.bio_urls)
    identity = set(_identity_words(reference))

    if cand_hosts:
        shown = candidate.link or next(iter(cand_hosts))
        if ref_hosts & cand_hosts:
            signals.append(Signal("real_link", "Links to the real account's website", 25))
        # Substring *within a domain label*, never within the whole URL. The
        # label restriction is what stops github.com/<name> reading as a
        # lookalike; the substring is what catches <name>airdrop.example.
        elif any(word in label
                 for host in cand_hosts - ref_hosts
                 for label in re.split(r"[.\-]", host)[:-1]
                 for word in identity if len(word) >= 4):
            signals.append(Signal("brandjack",
                                  f"Links to a lookalike domain: {shown}", 35))
        elif cand_hosts & FUNNEL_HOSTS:
            funnel = next(iter(cand_hosts & FUNNEL_HOSTS))
            signals.append(Signal("funnel", f"Funnels to a chat app: {funnel}", 20))

    if (_tokens(handle) | name_tokens) & SUPPORT_WORDS:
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
        # A pair is a hint; five is a network. Scale accordingly rather than
        # convicting on the minimum.
        weight = 10 if len(members) == 2 else 20
        for verdict in members:
            verdict.cluster = key
            verdict.cluster_size = len(members)
            verdict.signals.append(Signal(
                "cluster",
                f"One of {len(members)} accounts sharing this name and picture",
                weight,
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
