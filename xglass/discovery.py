"""Candidate discovery by name-space enumeration.

The original design assumed impersonators must appear near their target, in
replies and mentions. Measurement killed that: 12 of 14 confirmed matches —
including every high-reach account — never showed up in a reply sweep.

Impersonators do not reply to the victim. They squat the victim's *name-space*
and reach the audience through search, follows and DMs. So discovery is
enumeration of that name-space, ordered so that a truncated scan still finds
the accounts most likely to be impersonations.
"""
from __future__ import annotations

import re
from typing import Iterable, Iterator, List, Optional, Sequence

MAX_HANDLE_LEN = 15

# Characters impersonators swap because they are near-identical on screen.
# X handles are case-insensitive, so @realuserO_7 and @realusero_7 are the same
# account — everything here stays lowercase rather than doubling the search
# space for spellings that resolve identically.
HOMOGLYPHS: dict[str, tuple[str, ...]] = {
    "o": ("0",), "0": ("o",),
    "l": ("1", "i"), "1": ("l", "i"), "i": ("1", "l"),
    "s": ("5",), "5": ("s",),
    "a": ("4",), "4": ("a",),
    "e": ("3",), "3": ("e",),
    "g": ("9",), "9": ("g",),
    "b": ("6",), "6": ("b",),
}

# Suffixes that turn a handle into a plausible second account. Generic on
# purpose — these should work for any account, not one community's vocabulary.
# Bare digits are omitted here because _numbered() covers them exhaustively.
SUFFIXES: Sequence[str] = (
    "_", "__", "x", "xx", "tv", "hd",
    "real", "official", "hq", "team", "support", "help", "admin", "info",
    "alt", "backup", "private", "daily", "news", "fan", "page", "here",
)
PREFIXES: Sequence[str] = ("mr", "ms", "the", "real", "official", "its", "iam", "x")

_word = re.compile(r"[a-z0-9]+")


def _ok(handle: str) -> bool:
    return 1 <= len(handle) <= MAX_HANDLE_LEN and re.fullmatch(r"[A-Za-z0-9_]+", handle) is not None


def brand_terms(handle: str, display_name: str = "") -> List[str]:
    """Identity words worth squatting: the handle itself plus name fragments."""
    terms: List[str] = [handle.lower()]
    for word in _word.findall((display_name or "").lower()):
        if len(word) >= 4 and word not in terms:
            terms.append(word)
    # A two-word display name is often squatted as one token: "Silver Fox" -> silverfox
    words = [w for w in _word.findall((display_name or "").lower()) if len(w) >= 3]
    if len(words) >= 2:
        joined = "".join(words[:2])
        if len(joined) <= MAX_HANDLE_LEN and joined not in terms:
            terms.append(joined)
    return terms


def _homoglyph_swaps(handle: str, depth: int = 1) -> Iterator[str]:
    """Single-character lookalike substitutions, then pairs."""
    chars = list(handle)
    positions = [i for i, c in enumerate(chars) if c.lower() in HOMOGLYPHS]

    for i in positions:
        for repl in HOMOGLYPHS[chars[i].lower()]:
            out = chars.copy()
            out[i] = repl
            yield "".join(out)

    if depth < 2:
        return
    for a in range(len(positions)):
        for b in range(a + 1, len(positions)):
            ia, ib = positions[a], positions[b]
            for ra in HOMOGLYPHS[chars[ia].lower()]:
                for rb in HOMOGLYPHS[chars[ib].lower()]:
                    out = chars.copy()
                    out[ia], out[ib] = ra, rb
                    yield "".join(out)


def _affixed(term: str) -> Iterator[str]:
    for suffix in SUFFIXES:
        yield term + suffix
    for prefix in PREFIXES:
        yield prefix + term
    yield "_" + term


def stems(handle: str) -> List[str]:
    """Shortened roots impersonators build on.

    Real examples: @realuser0support and @realuser042 both hang off the stem
    "realuser0" — the handle with its last character dropped — not off the whole
    handle. Enumerating the full handle alone misses them.
    """
    out = [handle]
    for candidate in (handle[:-1], handle.rstrip("0123456789"), handle[:-2]):
        if len(candidate) >= 4 and candidate not in out:
            out.append(candidate)
    return out


def _separated(handle: str) -> Iterator[str]:
    """Underscore inserted at each interior position: realuser07 -> realuser_07."""
    for i in range(1, len(handle)):
        candidate = handle[:i] + "_" + handle[i:]
        if len(candidate) <= MAX_HANDLE_LEN:
            yield candidate


def _numbered(term: str) -> Iterator[str]:
    """Digit suffixes. Cheap, and impersonators lean on them heavily."""
    for n in range(10):
        yield f"{term}{n}"
    for n in range(100):
        yield f"{term}{n:02d}"


def permutations(
    handle: str,
    display_name: str = "",
    limit: int = 400,
    extra: Optional[Iterable[str]] = None,
) -> List[str]:
    """Candidate handles, most-likely-first, excluding the target itself.

    Ordering matters more than completeness: a scan capped at 100 should still
    surface the obvious impersonations.
    """
    handle = handle.lstrip("@")
    target = handle.lower()
    seen = {target}
    out: List[str] = []

    def add(candidate: str) -> bool:
        key = candidate.lower()
        if key in seen or not _ok(candidate):
            return False
        seen.add(key)
        out.append(candidate)
        return len(out) >= limit

    terms = brand_terms(handle, display_name)
    roots = stems(handle)

    # 1. Anything the caller already knows about — search hits, a prior scan.
    #    These are observed rather than guessed, so they earn the first slots.
    for candidate in extra or ():
        if add(candidate.lstrip("@")):
            return out

    # 2. Bare identity words — the most valuable squats.
    for term in terms[1:]:
        if add(term):
            return out

    # 3. Lookalike spellings of the handle.
    single_swaps = list(_homoglyph_swaps(handle, depth=1))
    for candidate in single_swaps:
        if add(candidate):
            return out

    # 4. Separators inserted into the handle.
    for candidate in _separated(handle):
        if add(candidate):
            return out

    # 5. Every stem with a plausible affix. Catches @realuser0support.
    for root in roots:
        for candidate in _affixed(root):
            if add(candidate):
                return out

    # 6. Lookalike spellings that also carry a separator: realuserO7 -> realuserO_7.
    for swapped in single_swaps:
        for candidate in _separated(swapped):
            if add(candidate):
                return out

    # 7. Identity words with affixes.
    for term in terms[1:]:
        for candidate in _affixed(term):
            if add(candidate):
                return out

    # 8. Numbered variants of each stem. Catches @realuser042.
    for root in roots:
        for candidate in _numbered(root):
            if add(candidate):
                return out

    # 9. Two-character lookalike spellings. Large, so it goes last.
    for candidate in _homoglyph_swaps(handle, depth=2):
        if add(candidate):
            return out

    return out
