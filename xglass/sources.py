"""Network access.

Every fetch in XGlass starts from user input, so this module is the security
boundary. Two rules hold everywhere:

1. A handle is validated against X's own grammar before it is ever
   interpolated into a URL.
2. Only hosts on ALLOWED_HOSTS are contacted, and that is re-checked on every
   redirect hop rather than trusted once.

See SECURITY.md.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

import requests
from PIL import Image

# X allows 1-15 characters of [A-Za-z0-9_]. Anything else is not a handle and
# must never reach a URL.
#
# \Z, not $. Python's $ also matches immediately before a trailing newline, so
# "user\n" satisfies a $-anchored pattern and would then be interpolated into a
# request URL. \Z anchors at the true end of the string.
HANDLE_RE = re.compile(r"\A[A-Za-z0-9_]{1,15}\Z")

ALLOWED_HOSTS = frozenset({"api.fxtwitter.com", "pbs.twimg.com"})

PROFILE_ENDPOINT = "https://api.fxtwitter.com/{handle}"
USER_AGENT = "XGlass/0.1 (+https://github.com/AIEngineerX/XGlass)"

MAX_IMAGE_BYTES = 8 * 1024 * 1024        # 8 MB
MAX_IMAGE_PIXELS = 40_000_000            # decompression-bomb ceiling
MAX_REDIRECTS = 3
TIMEOUT = (5, 20)                        # connect, read

# Pillow's own global guard, set well below the default 178M.
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class SourceError(RuntimeError):
    """Upstream refused, or returned something we will not process."""


class UnsafeURL(SourceError):
    """A URL pointed somewhere outside the allowlist."""


def valid_handle(handle: str) -> bool:
    return bool(HANDLE_RE.match(handle or ""))


def require_handle(handle: str) -> str:
    h = (handle or "").strip().lstrip("@")
    if not valid_handle(h):
        raise SourceError(
            "That is not a valid X handle. Handles are 1-15 characters, "
            "letters, numbers and underscores only."
        )
    return h


def _check_host(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise UnsafeURL(f"Refusing to fetch {parsed.scheme}://{parsed.hostname}")


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    return s


def _get(url: str, session: Optional[requests.Session] = None, stream: bool = False):
    """GET with the host allowlist enforced on every redirect hop."""
    s = session or _session()
    for _ in range(MAX_REDIRECTS + 1):
        _check_host(url)
        resp = s.get(url, timeout=TIMEOUT, allow_redirects=False, stream=stream)
        if resp.status_code in (301, 302, 303, 307, 308):
            nxt = resp.headers.get("Location")
            resp.close()
            if not nxt:
                raise SourceError("Redirect without a destination")
            url = requests.compat.urljoin(url, nxt)
            continue
        return resp
    raise SourceError("Too many redirects")


@dataclass
class Profile:
    """What XGlass knows about one account."""
    handle: str
    name: str = ""
    bio: str = ""
    link: str = ""
    followers: int = 0
    following: int = 0
    joined: Optional[datetime] = None
    verified: bool = False
    avatar_url: str = ""
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def age_days(self) -> Optional[int]:
        if not self.joined:
            return None
        return (datetime.now(timezone.utc) - self.joined).days

    @property
    def profile_url(self) -> str:
        return f"https://x.com/{self.handle}"


def _parse_joined(value: str) -> Optional[datetime]:
    try:
        return datetime.strptime(value, "%a %b %d %H:%M:%S %z %Y")
    except (ValueError, TypeError):
        return None


def fetch_profile(handle: str, session: Optional[requests.Session] = None) -> Optional[Profile]:
    """Look up one account. Returns None if it does not exist.

    Distinguishing "no such account" from "we were throttled" matters: a
    scanner that silently treats failures as clean under-reports.
    """
    h = require_handle(handle)
    resp = _get(PROFILE_ENDPOINT.format(handle=h), session)
    if resp.status_code == 404:
        return None
    if resp.status_code == 429:
        raise SourceError("Upstream rate limit reached. Slow down and retry.")
    if resp.status_code >= 400:
        raise SourceError(f"Profile lookup failed ({resp.status_code})")

    payload = resp.json()
    user = payload.get("user")
    if not user:
        return None

    website = user.get("website") or {}
    verification = user.get("verification") or {}
    return Profile(
        handle=user.get("screen_name") or h,
        name=user.get("name") or "",
        bio=user.get("description") or "",
        link=(website.get("display_url") or website.get("url") or ""),
        followers=int(user.get("followers") or 0),
        following=int(user.get("following") or 0),
        joined=_parse_joined(user.get("joined") or ""),
        verified=bool(verification.get("verified")),
        avatar_url=user.get("avatar_url") or "",
        raw=user,
    )


def full_size(avatar_url: str) -> str:
    """X serves a 48px avatar by default — far too small to fingerprint."""
    for suffix in ("_normal", "_bigger", "_mini"):
        if suffix in avatar_url:
            return avatar_url.replace(suffix, "_400x400")
    return avatar_url


def fetch_image(url: str, session: Optional[requests.Session] = None) -> Image.Image:
    """Download and decode an avatar, with the byte and pixel caps enforced."""
    resp = _get(full_size(url), session, stream=True)
    try:
        if resp.status_code >= 400:
            raise SourceError(f"Image fetch failed ({resp.status_code})")

        declared = resp.headers.get("Content-Length")
        if declared and int(declared) > MAX_IMAGE_BYTES:
            raise SourceError("Image exceeds the size limit")

        buf = io.BytesIO()
        for chunk in resp.iter_content(64 * 1024):
            buf.write(chunk)
            if buf.tell() > MAX_IMAGE_BYTES:
                raise SourceError("Image exceeds the size limit")
    finally:
        resp.close()

    return decode_image(buf.getvalue())


def decode_image(data: bytes) -> Image.Image:
    """Decode bytes to an image, rejecting anything oversized or unreadable.

    Used for uploads as well as downloads, so it must not trust the source.
    """
    if len(data) > MAX_IMAGE_BYTES:
        raise SourceError("Image exceeds the size limit")
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()                      # structural check, consumes the file
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_IMAGE_PIXELS:
            raise SourceError("Image dimensions exceed the limit")
        return img.convert("RGB")
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError("That file could not be read as an image") from exc
