"""The controls described in SECURITY.md, asserted rather than promised.

Everything XGlass fetches starts as user input, so these are the tests that
matter most after separation.
"""
from __future__ import annotations

import io

import pytest
from PIL import Image

from xglass import sources
from xglass.sources import SourceError, UnsafeURL


# --- handle validation: the first line against SSRF -------------------------

@pytest.mark.parametrize("handle", [
    "realuser07", "a", "A_1", "_underscore", "x" * 15,
])
def test_valid_handles_are_accepted(handle):
    assert sources.valid_handle(handle)


@pytest.mark.parametrize("handle", [
    "", "x" * 16, "has space", "has-dash", "has.dot", "has/slash",
    "127.0.0.1", "a@b", "../../etc/passwd", "user?x=1",
    "http://evil.example", "%2e%2e", "user\x00", "user\tx", "ünïcode",
    "user\nevil", "user\r\nHost: evil",
])
def test_hostile_handles_are_rejected(handle):
    assert not sources.valid_handle(handle)
    with pytest.raises(SourceError):
        sources.require_handle(handle)


def test_a_trailing_newline_does_not_slip_through_validation():
    """Regression: Python's `$` matches before a trailing newline.

    A `$`-anchored pattern accepts "user\\n" as valid, which would then be
    interpolated into a request URL. The pattern is anchored with \\Z instead.
    """
    assert not sources.valid_handle("user\n")
    assert not sources.valid_handle("realuser07\n")
    assert not sources.valid_handle("realuser07\r\n")


@pytest.mark.parametrize("raw", [
    "  realuser07  ", "@realuser07", "realuser07\n", "\trealuser07\r\n",
])
def test_surrounding_whitespace_is_normalised_away(raw):
    """People paste handles with stray whitespace and a leading @."""
    assert sources.require_handle(raw) == "realuser07"


def test_whatever_require_handle_returns_is_always_valid():
    """The invariant that matters: it either raises, or returns something safe
    to put in a URL. Never a passthrough."""
    for raw in ["  realuser07 ", "@x", "user\n", "a_1", "  @Ok_9\t"]:
        try:
            out = sources.require_handle(raw)
        except SourceError:
            continue
        assert sources.HANDLE_RE.match(out), f"{raw!r} normalised to unsafe {out!r}"


def test_ordinary_words_are_valid_handles():
    """"localhost" is a legal X handle. The host allowlist is what protects
    against SSRF, not a blocklist of scary-looking words — a blocklist would
    reject real users and still miss the real attack."""
    assert sources.valid_handle("localhost")
    assert sources.valid_handle("admin")


def test_a_leading_at_sign_is_tolerated():
    assert sources.require_handle("@realuser07") == "realuser07"


# --- host allowlist ---------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://api.fxtwitter.com/x",          # plain http
    "https://evil.example/x",
    "https://localhost/x",
    "https://127.0.0.1/x",
    "https://169.254.169.254/latest/meta-data/",   # cloud metadata
    "https://api.fxtwitter.com.evil.example/x",    # suffix trick
    "file:///etc/passwd",
    "https://[::1]/x",
])
def test_disallowed_hosts_are_refused(url):
    with pytest.raises(UnsafeURL):
        sources._check_host(url)


@pytest.mark.parametrize("url", [
    "https://api.fxtwitter.com/realuser07",
    "https://pbs.twimg.com/profile_images/1/x_400x400.jpg",
])
def test_allowed_hosts_pass(url):
    sources._check_host(url)          # must not raise


def test_the_allowlist_is_small_and_explicit():
    """This test exists to make widening the network surface a decision.

    Every host here is somewhere user input can send a request. Adding one
    should require editing this line and saying why in SECURITY.md, not just
    appending to a set.
    """
    assert sources.ALLOWED_HOSTS == frozenset({
        "api.fxtwitter.com",     # profile data
        "pbs.twimg.com",         # pictures, path-pinned
        "api.memory.lol",        # observed handle history, matches only
    })


def test_the_history_host_is_path_pinned():
    with pytest.raises(UnsafeURL):
        sources._check_host("https://api.memory.lol/admin")
    sources._check_host("https://api.memory.lol/v1/tw/id/12")


def test_handle_history_never_raises():
    """History is an enrichment. A failure there must not fail a scan."""
    assert sources.handle_history("") == {}
    assert sources.handle_history("not-an-id") == {}
    assert sources.handle_history("../../etc") == {}


# --- image handling ---------------------------------------------------------

def _png_bytes(width: int, height: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (10, 20, 30)).save(buf, "PNG")
    return buf.getvalue()


def test_a_normal_image_decodes():
    img = sources.decode_image(_png_bytes(400, 400))
    assert img.size == (400, 400)
    assert img.mode == "RGB"


def test_oversized_payloads_are_refused():
    with pytest.raises(SourceError):
        sources.decode_image(b"\x89PNG\r\n\x1a\n" + b"0" * (sources.MAX_IMAGE_BYTES + 1))


def test_non_images_are_refused():
    for payload in (b"", b"not an image", b"<svg onload=alert(1)>", b"%PDF-1.4"):
        with pytest.raises(SourceError):
            sources.decode_image(payload)


def test_pillows_pixel_ceiling_is_lowered():
    """Pillow's default allows ~178M pixels. That is a decompression bomb."""
    assert Image.MAX_IMAGE_PIXELS == sources.MAX_IMAGE_PIXELS
    assert sources.MAX_IMAGE_PIXELS <= 40_000_000


def test_upload_and_download_share_one_decoder():
    """An uploaded file gets no more trust than a fetched one."""
    import inspect
    assert "decode_image" in inspect.getsource(sources.fetch_image)


# --- failure modes ----------------------------------------------------------

def test_missing_accounts_and_errors_are_distinguishable():
    """A scanner that reads a rate limit as "no such account" under-reports."""
    import inspect
    src = inspect.getsource(sources.fetch_profile)
    assert "return None" in src and "429" in src, (
        "fetch_profile must return None for 404 and raise for throttling")
