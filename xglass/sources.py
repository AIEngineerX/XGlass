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
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

import requests
from PIL import Image, ImageOps

# X allows 1-15 characters of [A-Za-z0-9_]. Anything else is not a handle and
# must never reach a URL.
#
# \Z, not $. Python's $ also matches immediately before a trailing newline, so
# "user\n" satisfies a $-anchored pattern and would then be interpolated into a
# request URL. \Z anchors at the true end of the string.
HANDLE_RE = re.compile(r"\A[A-Za-z0-9_]{1,15}\Z")

# Host -> path prefixes that host is allowed to serve. An empty tuple means any
# path. Pinning the path matters: without it a manipulated avatar_url can pull
# any object from the CDN, not just a profile picture.
ALLOWED: dict[str, tuple[str, ...]] = {
    "api.fxtwitter.com": (),
    "pbs.twimg.com": ("/profile_images/", "/profile_banners/", "/media/"),
    # Public archive of observed X handle history, keyed by account id. Read
    # only, no auth. Queried for matched candidates only, never for the whole
    # candidate list, so it adds one request per match rather than per check.
    "api.memory.lol": ("/v1/tw/",),
}
ALLOWED_HOSTS = frozenset(ALLOWED)
ALLOWED_PORTS = frozenset({443, None})      # None = the https default

# v2 carries about_account, which is the only place a handle rename shows up.
# A purchased 2014 account renamed last week is the shape an old join date
# otherwise reads as innocent.
PROFILE_ENDPOINT = "https://api.fxtwitter.com/2/profile/{handle}?about_account=1"
USER_AGENT = "XGlass/0.1 (+https://github.com/AIEngineerX/XGlass)"

MAX_IMAGE_BYTES = 8 * 1024 * 1024        # 8 MB
MAX_IMAGE_PIXELS = 40_000_000            # decompression-bomb ceiling
MAX_PROFILE_BYTES = 512 * 1024           # a profile JSON is a few KB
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
    """Scheme, host, port and path prefix. Re-run on every redirect hop."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise UnsafeURL(f"Refusing non-https URL: {parsed.scheme}://{parsed.hostname}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED:
        raise UnsafeURL(f"Refusing to fetch host {host or '(none)'}")
    try:
        port = parsed.port
    except ValueError:                      # malformed port in the authority
        raise UnsafeURL("Refusing URL with an unparseable port")
    if port not in ALLOWED_PORTS:
        raise UnsafeURL(f"Refusing non-standard port {port} on {host}")
    prefixes = ALLOWED[host]
    if prefixes and not any(parsed.path.startswith(p) for p in prefixes):
        raise UnsafeURL(f"Refusing path {parsed.path!r} on {host}")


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
    # X's `verified` is true for any paying Premium subscriber. The type is what
    # carries meaning: government and business are ID-gated, individual is $8.
    verified_type: str = ""       # individual | organization | government | ""
    avatar_url: str = ""
    banner_url: str = ""
    # The account id is the only stable identity. Handles are aliases and can be
    # sold, renamed and re-registered.
    user_id: str = ""
    protected: bool = False
    renamed_at: Optional[datetime] = None
    rename_count: int = 0
    # {handle: (first_seen, last_seen)} from the public archive, oldest first.
    past_handles: tuple = ()
    bio_urls: tuple = ()          # links inside the bio, not the website field
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def age_days(self) -> Optional[int]:
        if not self.joined:
            return None
        return (datetime.now(timezone.utc) - self.joined).days

    @property
    def profile_url(self) -> str:
        return f"https://x.com/{self.handle}"

    @property
    def days_since_rename(self) -> Optional[int]:
        if not self.renamed_at:
            return None
        return (datetime.now(timezone.utc) - self.renamed_at).days


def _bio_urls(user: dict) -> tuple:
    """Links inside the bio text.

    A funnel usually lives in the bio, not in the website field, so scoring
    only the website field misses the commonest placement.
    """
    out = []
    raw = user.get("raw_description") or {}
    for facet in (raw.get("facets") or []):
        url = facet.get("display_url") or facet.get("expanded_url") or facet.get("url")
        if url:
            out.append(url)
    entities = ((user.get("profile_bio") or {}).get("entities") or {})
    for section in ("description", "url"):
        for item in ((entities.get(section) or {}).get("urls") or []):
            url = item.get("display_url") or item.get("expanded_url")
            if url:
                out.append(url)
    text = user.get("description") or ""
    out.extend(re.findall(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s]*)?", text, re.I))
    seen, unique = set(), []
    for url in out:
        key = url.lower().strip("/")
        if key not in seen:
            seen.add(key)
            unique.append(url)
    return tuple(unique[:10])


def _parse_iso(value) -> Optional[datetime]:
    """ISO-8601 timestamp from about_account, which uses a different format
    from the joined field."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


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
    resp = _get(PROFILE_ENDPOINT.format(handle=h), session, stream=True)
    try:
        if resp.status_code == 404:
            return None
        if resp.status_code == 429:
            raise SourceError("Upstream rate limit reached. Slow down and retry.")
        if resp.status_code >= 400:
            raise SourceError(f"Profile lookup failed ({resp.status_code})")

        # Upstream is a third-party service, not a trusted peer. Bound the body
        # rather than handing an unbounded stream to the JSON parser.
        body = bytearray()
        for chunk in resp.iter_content(32 * 1024):
            body.extend(chunk)
            if len(body) > MAX_PROFILE_BYTES:
                raise SourceError("Profile response was implausibly large")
    finally:
        resp.close()

    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise SourceError("Profile response was not valid JSON") from exc

    # The body carries its own status. A suspended account is not a missing
    # one, and reporting it as missing makes a suspended impersonator look
    # clean — the worst failure mode a detector has.
    reason = str(payload.get("reason") or "").lower()
    if reason in ("suspended", "protected", "private"):
        raise SourceError(f"@{h} is {reason}")
    code = payload.get("code")
    if code is not None and int(code) != 200:
        if int(code) == 404:
            return None
        raise SourceError(f"Profile lookup failed upstream (code {code})")

    user = payload.get("user")
    if not user:
        return None

    website = user.get("website") or {}
    verification = user.get("verification") or {}
    bio_urls = _bio_urls(user)
    about = user.get("about_account") or {}
    renames = about.get("username_changes") or {}
    return Profile(
        handle=user.get("screen_name") or h,
        name=user.get("name") or "",
        bio=user.get("description") or "",
        link=(website.get("display_url") or website.get("url") or ""),
        followers=int(user.get("followers") or 0),
        following=int(user.get("following") or 0),
        joined=_parse_joined(user.get("joined") or ""),
        verified=bool(verification.get("verified")),
        verified_type=(verification.get("type") or "").lower(),
        avatar_url=user.get("avatar_url") or "",
        banner_url=user.get("banner_url") or "",
        user_id=str(user.get("id") or ""),
        protected=bool(user.get("protected")),
        renamed_at=_parse_iso(renames.get("last_changed_at")),
        rename_count=int(renames.get("count") or 0),
        bio_urls=bio_urls,
        raw=user,
    )


# _normal is 48px, _bigger 73px, _mini 24px, and X also serves _200x200 and
# other explicit sizes. Anything under 400px is too small to fingerprint well,
# so normalise every known variant rather than a hand-listed three.
_SIZE_SUFFIX = re.compile(r"_(?:normal|bigger|mini|\d{2,4}x\d{2,4})(?=\.[A-Za-z0-9]+$|$)")


HISTORY_ENDPOINT = "https://api.memory.lol/v1/tw/id/{user_id}"


def handle_history(user_id: str, session: Optional[requests.Session] = None) -> dict:
    """Handles this account has been observed using, oldest first.

    X exposes that a handle changed and when, but never what it was before.
    This is a public archive of observed names, so it is partial by nature: it
    only knows what it crawled. An empty result means "not archived", never
    "never renamed".

    Returns {handle: (first_seen, last_seen)}. Failures return {} rather than
    raising, because history is an enrichment and must not fail a scan.
    """
    if not str(user_id).isdigit():
        return {}
    try:
        resp = _get(HISTORY_ENDPOINT.format(user_id=user_id), session, stream=True)
        if resp.status_code != 200:
            return {}
        body = bytearray()
        for chunk in resp.iter_content(32 * 1024):
            body.extend(chunk)
            if len(body) > MAX_PROFILE_BYTES:
                return {}
        payload = json.loads(body)
    except Exception:
        return {}
    finally:
        try:
            resp.close()
        except Exception:
            pass

    names = payload.get("screen_names") or {}
    out = {}
    for handle, span in names.items():
        if isinstance(span, list) and span:
            out[handle] = (span[0], span[-1] if len(span) > 1 else span[0])
        else:
            out[handle] = ("", "")
    # Oldest first, so "previously known as" reads in the right order.
    return dict(sorted(out.items(), key=lambda kv: kv[1][0]))


def full_size(avatar_url: str) -> str:
    """Rewrite an avatar URL to the 400x400 variant."""
    return _SIZE_SUFFIX.sub("_400x400", avatar_url or "")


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
            raise SourceError(
                f"That picture is {img.width}x{img.height}, over the "
                f"{MAX_IMAGE_PIXELS // 1_000_000} megapixel limit")

        # A photo straight off a phone carries its orientation in EXIF rather
        # than in the pixels. Without this, an uploaded reference hashes in
        # disk orientation and misses the very copies it is looking for.
        img = ImageOps.exif_transpose(img) or img

        # Flatten transparency onto white rather than letting convert("RGB")
        # discard the alpha channel. X serves opaque JPEGs, so a transparent
        # PNG must be composited the same way to hash alike.
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            canvas = Image.new("RGB", img.size, (255, 255, 255))
            canvas.paste(img, mask=img.split()[-1])
            return canvas
        return img.convert("RGB")
    except SourceError:
        raise
    except Image.DecompressionBombError as exc:
        # Pillow's own ceiling fires before ours on some formats. Say which
        # limit was hit rather than reporting a generic decode failure.
        raise SourceError(
            f"That picture is too large to process safely "
            f"(over {MAX_IMAGE_PIXELS // 1_000_000} megapixels)") from exc
    except Exception as exc:
        raise SourceError("That file could not be read as an image") from exc
