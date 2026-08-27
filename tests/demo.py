"""Render the results page with fictional data, for documentation screenshots.

    python -m tests.demo          # writes out/demo.html

A screenshot of a real scan would put real accounts, labelled as impersonators,
into a public repository. That is what docs/RESPONSIBLE-USE.md and the code of
conduct exist to prevent, and a defamation risk besides. This renders the actual
template and the actual scoring against invented accounts, so the screenshot is
honest about the interface without naming anyone.
"""
from __future__ import annotations

import pathlib
from datetime import datetime, timedelta, timezone

from jinja2 import Environment, FileSystemLoader, select_autoescape

from xglass import __version__, scoring
from xglass.scan import ScanResult
from xglass.sources import Profile

NOW = datetime.now(timezone.utc)


def make_avatars(out: pathlib.Path) -> list:
    """Invented profile pictures, generated locally.

    Using a real person's photograph in documentation would be the same mistake
    as naming a real account. These are the synthetic images the test fixtures
    use, which read as photographs to the eye and to the hash.
    """
    from tests.conftest import synthetic_photo
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, seed in enumerate((11, 12, 13, 14, 15, 16)):
        name = f"demo-avatar-{i}.jpg"
        synthetic_photo(seed).resize((400, 400)).save(out / name, "JPEG", quality=88)
        paths.append(name)
    return paths


AVATARS = []


def person(handle, name, bio="", link="", followers=0, days=900, avatar="",
           verified=False, vtype="", bio_urls=(), past=(), renamed=None):
    return Profile(
        handle=handle, name=name, bio=bio, link=link, followers=followers,
        joined=NOW - timedelta(days=days), avatar_url=avatar, verified=verified,
        verified_type=vtype, bio_urls=tuple(bio_urls), past_handles=tuple(past),
        renamed_at=NOW - timedelta(days=renamed) if renamed else None,
    )


def _avatar(i):
    return AVATARS[i] if AVATARS else ""

def candidates():
  REFERENCE = person("silverfox", "Silver Fox", bio="wildlife photography, mostly foxes",
                     link="silverfox.example", followers=482_300, avatar=_avatar(0))
  return REFERENCE, [
    (person("si1verfox", "Silver Fox", bio="wildlife photography, mostly foxes",
            link="silverfox.example", followers=1_240, days=41, avatar=_avatar(1)), 0),
    (person("silverfox_hq", "Silver Fox ✓", bio="Official account. DM for collab.",
            bio_urls=("linktr.ee/silverfox",), followers=18_400, days=2200,
            verified=True, vtype="individual", past=("cheapdeals_uk", "footy_banter11"),
            renamed=26, avatar=_avatar(2)), 12),
    (person("user48291011", "Silver Fox", bio="photographer | prints available",
            link="t.me/silverfoxprints", followers=6_950, days=1500,
            verified=True, vtype="individual", avatar=_avatar(3)), 44),
    (person("silverfoxfans", "Silver Fox Fan Page", bio="daily fox photos, not affiliated",
            followers=3_100, days=1800, avatar=_avatar(4)), 0),
    (person("foxpicsdaily", "Fox Pics Daily", bio="i just like foxes",
            followers=740, avatar=_avatar(5)), 62),
  ]


def build() -> ScanResult:
    REFERENCE, cands = candidates()
    verdicts = []
    for profile, distance in cands:
        from xglass import hashing
        verdicts.append(scoring.Verdict(
            profile=profile, distance=distance,
            match_note=hashing.describe(distance, 70),
            match_confidence=hashing.confidence(distance, 70),
            signals=scoring.score(profile, REFERENCE, distance, 70),
        ))
    scoring.apply_clusters(verdicts)
    result = ScanResult(reference=REFERENCE, threshold=70, duration=38.0)
    result.checked, result.existing = 250, 61
    result.matches = sorted(verdicts, key=lambda v: -v.urgency)
    result.clusters = scoring.clusters(verdicts)
    return result


def main() -> int:
    global AVATARS
    AVATARS = make_avatars(pathlib.Path("out"))
    base = pathlib.Path("xglass")
    env = Environment(loader=FileSystemLoader(str(base / "templates")),
                      autoescape=select_autoescape(["html"]))
    template = env.get_template("results.html")

    class Req:                      # the template only reads request for url_for
        scope = {"type": "http"}

    html = template.render(
        request=Req(), r=build(), job="demo", version=__version__,
        tier_order=scoring.TIER_ORDER, tier_label=scoring.TIER_LABEL,
        tier_meaning=scoring.TIER_MEANING,
    )
    # Serve the real stylesheet from disk so the screenshot matches the app.
    html = html.replace('href="/static/', 'href="../xglass/static/')
    html = html.replace('src="/static/', 'src="../xglass/static/')

    out = pathlib.Path("out"); out.mkdir(exist_ok=True)
    (out / "demo.html").write_text(html, encoding="utf-8")
    print(f"wrote out/demo.html — {len(build().matches)} fictional accounts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
