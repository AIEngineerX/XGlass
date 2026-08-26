"""Adversarial sweep — deliberately try to break every layer.

    python -m tests.adversarial

Not a pass/fail suite. It throws hostile and degenerate input at each module
and reports what crashed, what returned nonsense, and what held. Anything it
finds should become a real test in tests/.
"""
from __future__ import annotations

import io
import traceback
from datetime import datetime, timedelta, timezone

from PIL import Image

from xglass import discovery, hashing, scoring, sources
from xglass.sources import Profile, SourceError

PASS, FAIL, ODD = "ok", "CRASH", "SUSPECT"
results = []


def probe(area, label, fn, expect_ok=True):
    try:
        value = fn()
    except SourceError as exc:
        results.append((area, label, PASS if not expect_ok else ODD,
                        f"raised SourceError: {str(exc)[:60]}"))
        return None
    except Exception:
        results.append((area, label, FAIL,
                        traceback.format_exc().strip().splitlines()[-1][:90]))
        return None
    results.append((area, label, PASS, repr(value)[:70]))
    return value


DEFAULT_FILL = {"L": 120, "I;16": 900, "P": 3, "1": 1,
                "CMYK": (10, 20, 30, 5), "RGBA": (120, 90, 60, 255)}


def img(mode="RGB", size=(400, 400), colour=None):
    """Mode-appropriate fill: PIL rejects an RGB tuple for a greyscale image."""
    if colour is None:
        colour = DEFAULT_FILL.get(mode, (120, 90, 60))
    return Image.new(mode, size, colour)


def encoded(image, fmt, **kw):
    b = io.BytesIO(); image.save(b, fmt, **kw); return b.getvalue()


def run():
    # ---------------- handles ----------------
    for h in ("a", "1", "_", "___", "0" * 15, "_leading", "trailing_",
              "MiXeDcAsE", "9999999999"):
        probe("handle", f"valid: {h!r}", lambda h=h: sources.require_handle(h))
    for h in ("", " ", "@", "@@x", "x" * 16, "a b", "‮evil", "null",
              "\U0001f600", "٠١٢", "x﻿"):
        probe("handle", f"hostile: {h!r}", lambda h=h: sources.require_handle(h),
              expect_ok=False)

    # ---------------- discovery ----------------
    for h, n in (("a", ""), ("_", "_"), ("0" * 15, "x" * 200), ("ab", "🔥" * 50),
                 ("x", None), ("aaaaaaaaaaaaaaa", "Ghøst"), ("__", "日本語 中文")):
        probe("discovery", f"permutations({h!r}, {str(n)[:14]!r})",
              lambda h=h, n=n: len(discovery.permutations(h, n or "", limit=200)))
    out = discovery.permutations("realuser07", "Silver Fox", limit=300)
    bad = [c for c in out if not sources.valid_handle(c)]
    results.append(("discovery", "every candidate is a legal handle",
                    PASS if not bad else FAIL, f"{len(bad)} illegal: {bad[:3]}"))

    # ---------------- images ----------------
    cases = {
        "1x1 pixel": encoded(img(size=(1, 1)), "PNG"),
        "grayscale": encoded(img("L"), "PNG"),
        "CMYK jpeg": encoded(img("CMYK"), "JPEG"),
        "palette + alpha": encoded(img("RGBA", colour=(1, 2, 3, 0)).convert("P"), "PNG"),
        "16-bit": encoded(img("I;16"), "PNG"),
        "animated gif": encoded(img("P"), "GIF"),
        "huge dimensions": encoded(img(size=(9000, 9000)), "PNG"),
        "truncated png": encoded(img(), "PNG")[:200],
        "empty": b"",
        "svg (not raster)": b"<svg xmlns='http://www.w3.org/2000/svg'><rect/></svg>",
        "zip disguised": b"PK\x03\x04" + b"\x00" * 400,
    }
    for label, data in cases.items():
        expect = label not in ("truncated png", "empty", "svg (not raster)",
                               "zip disguised", "huge dimensions")
        decoded = probe("image", f"decode {label}", lambda d=data: sources.decode_image(d),
                        expect_ok=expect)
        if decoded is not None:
            probe("image", f"hash {label}", lambda i=decoded: hashing.phash(i))
            probe("image", f"reference set {label}",
                  lambda i=decoded: len(hashing.reference_set(i)))

    # a solid colour: the degenerate case for a DCT hash
    flat = [hashing.phash(img(colour=c)) for c in ((0, 0, 0), (255, 255, 255), (128, 128, 128))]
    results.append(("image", "solid colours do not all collide",
                    PASS if len(set(flat)) > 1 else FAIL, f"{len(set(flat))} distinct of 3"))

    # ---------------- scoring ----------------
    now = datetime.now(timezone.utc)
    def P(**kw):
        base = dict(handle="x", name="", bio="", link="", followers=0,
                    joined=now - timedelta(days=500))
        base.update(kw); return Profile(**base)

    ref = P(handle="target07", name="Silver Fox", bio="hello", link="silverfox.example")
    weird = {
        "empty everything": P(),
        "no join date": P(joined=None),
        "future join date": P(joined=now + timedelta(days=30)),
        "negative followers": P(followers=-5),
        "enormous bio": P(bio="x" * 100_000),
        "enormous name": P(name="y" * 50_000),
        "RTL override name": P(name="‮Silver Fox"),
        "null in bio": P(bio="a\x00b"),
        "link without scheme": P(link="silverfox.example/path"),
        "link that is only a scheme": P(link="https://"),
        "malformed link": P(link="ht!tp://[::bad]"),
        "bio urls as list": P(bio_urls=("t.me/x", "", None)),
        "emoji name": P(name="🔥" * 100),
    }
    for label, cand in weird.items():
        probe("scoring", label, lambda c=cand: len(scoring.score(c, ref, 0, 70)))
    probe("scoring", "reference with empty everything",
          lambda: len(scoring.score(P(name="Silver Fox"), P(), 0, 70)))
    probe("scoring", "cluster_key on empty", lambda: scoring.cluster_key(""))
    probe("scoring", "cluster_key on emoji only", lambda: scoring.cluster_key("🔥🔥"))

    v = scoring.Verdict(profile=P(followers=0), distance=0, match_note="", match_confidence=1.0,
                        signals=scoring.score(P(), ref, 0, 70))
    probe("scoring", "urgency with zero followers", lambda: v.urgency)

    # ---------------- avatar url rewriting ----------------
    for u in ("", "https://pbs.twimg.com/profile_images/1/a_normal.jpg",
              "https://pbs.twimg.com/profile_images/1/a.jpg",
              "https://pbs.twimg.com/profile_images/1/a_normal_normal.jpg",
              "not a url"):
        probe("avatar", f"full_size({u[-28:]!r})", lambda u=u: sources.full_size(u))

    # ---------------- report ----------------
    width = max(len(a) for a, _, _, _ in results)
    crashes = [r for r in results if r[2] == FAIL]
    suspect = [r for r in results if r[2] == ODD]
    for area, label, state, detail in results:
        if state != PASS:
            print(f"  [{state:<7}] {area:<{width}}  {label}\n{'':<14}{detail}")
    print(f"\n  {len(results)} probes · {len(crashes)} crashes · {len(suspect)} suspect")
    if not crashes and not suspect:
        print("  nothing broke")
    return crashes, suspect


if __name__ == "__main__":
    run()
