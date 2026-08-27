"""Running a scan.

Fetch the reference, enumerate its name-space, fingerprint every candidate's
picture, score what matches.

Fingerprinting is effectively free — thousands per second on one core. The cost
and the wall-clock is all in fetching candidates, so that is what is bounded
and rate-limited here.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence

from PIL import Image

from . import discovery, hashing, scoring
from .sources import (Profile, SourceError, fetch_image, fetch_profile,
                      handle_history, require_handle, _session)

DEFAULT_WORKERS = 8
DEFAULT_LIMIT = 250
# Politeness ceiling for a public deployment. fxtwitter is a volunteer service.
DEFAULT_RATE = 12.0                       # requests per second, whole process

ProgressFn = Callable[[int, int, str], None]


class _RateLimiter:
    """Token-bucket, shared across worker threads."""

    def __init__(self, per_second: float):
        self._interval = 1.0 / per_second if per_second > 0 else 0.0
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        if not self._interval:
            return
        with self._lock:
            now = time.monotonic()
            if self._next < now:
                self._next = now
            delay = self._next - now
            self._next += self._interval
        if delay > 0:
            time.sleep(delay)


@dataclass
class ScanResult:
    reference: Profile
    matches: List[scoring.Verdict] = field(default_factory=list)
    clusters: List[dict] = field(default_factory=list)
    checked: int = 0
    existing: int = 0
    threshold: int = hashing.DEFAULT_THRESHOLD
    duration: float = 0.0
    reference_source: str = "account"     # "account" or "upload"
    # A thumbnail of the picture actually searched for. When someone uploads an
    # old avatar, showing the account's current one as "the reference" is simply
    # wrong. Small on purpose: jobs are held in memory.
    reference_thumb: bytes = b""
    errors: List[str] = field(default_factory=list)

    @property
    def total_reach(self) -> int:
        return sum(v.reach for v in self.matches)

    def by_tier(self) -> dict:
        counts = {t: 0 for t in scoring.TIER_ORDER}
        for verdict in self.matches:
            counts[verdict.tier] += 1
        return counts


def scan(
    handle: str,
    reference_image: Optional[Image.Image] = None,
    limit: int = DEFAULT_LIMIT,
    workers: int = DEFAULT_WORKERS,
    threshold: int = hashing.DEFAULT_THRESHOLD,
    extra_candidates: Optional[Sequence[str]] = None,
    rate: float = DEFAULT_RATE,
    progress: Optional[ProgressFn] = None,
) -> ScanResult:
    """Scan `handle`'s name-space for accounts using its profile picture.

    Pass `reference_image` to search for a picture the account is not currently
    using — an old avatar, or one supplied by whoever is being impersonated.
    """
    started = time.monotonic()
    target = require_handle(handle)
    session = _session()
    limiter = _RateLimiter(rate)

    limiter.wait()
    reference = fetch_profile(target, session)
    if reference is None:
        raise SourceError(f"No X account found for @{target}")

    if reference_image is None:
        if not reference.avatar_url:
            raise SourceError(f"@{target} has no profile picture to search for")
        limiter.wait()
        reference_image = fetch_image(reference.avatar_url, session)
        source = "account"
    else:
        source = "upload"

    refs = hashing.reference_set(reference_image)
    candidates = discovery.permutations(
        reference.handle, reference.name, limit=limit, extra=extra_candidates
    )

    result = ScanResult(reference=reference, threshold=threshold, reference_source=source)
    try:
        import io as _io
        thumb = reference_image.copy()
        thumb.thumbnail((400, 400), Image.Resampling.LANCZOS)
        buf = _io.BytesIO()
        thumb.convert("RGB").save(buf, "JPEG", quality=82)
        result.reference_thumb = buf.getvalue()
    except Exception:
        result.reference_thumb = b""
    total = len(candidates)
    done = threading.Lock()
    counter = {"n": 0}

    def check(candidate: str) -> Optional[scoring.Verdict]:
        try:
            limiter.wait()
            profile = fetch_profile(candidate, session)
            if profile is None:
                return None
            if not profile.avatar_url:
                return None
            limiter.wait()
            image = fetch_image(profile.avatar_url, session)
            d = hashing.distance(refs, hashing.phash(image))
        except SourceError as exc:
            result.errors.append(f"@{candidate}: {exc}")
            return None
        except Exception as exc:                      # network flake, bad image
            result.errors.append(f"@{candidate}: {type(exc).__name__}")
            return None
        finally:
            if progress:
                with done:
                    counter["n"] += 1
                    progress(counter["n"], total, candidate)

        result.existing += 1
        if d > threshold:
            return None

        # Only matches get enriched. History costs a request each, and asking
        # for every candidate would triple the scan for data used on a handful.
        try:
            limiter.wait()
            history = handle_history(profile.user_id, session)
            profile.past_handles = tuple(
                h for h in history if h.lower() != profile.handle.lower())
        except Exception:
            profile.past_handles = ()

        return scoring.Verdict(
            profile=profile,
            distance=d,
            match_note=hashing.describe(d, threshold),
            match_confidence=hashing.confidence(d, threshold),
            signals=scoring.score(profile, reference, d, threshold),
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        verdicts = [v for v in pool.map(check, candidates) if v is not None]

    result.checked = total
    scoring.apply_clusters(verdicts)
    result.matches = sorted(verdicts, key=lambda v: -v.urgency)
    result.clusters = scoring.clusters(verdicts)
    result.duration = time.monotonic() - started
    return result
