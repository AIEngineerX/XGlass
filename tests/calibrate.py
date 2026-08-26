"""Calibration harness — measures the match threshold against real avatars.

Not a unit test. Run it deliberately:

    python -m tests.calibrate

It fetches a pool of public profile pictures, classifies each as photographic
or flat artwork by image structure rather than by guessing, and reports how far
apart unrelated avatars sit within each class. The threshold is only defensible
if unrelated pictures of a given kind stay well above it.

Uses public data only, and reports distributions rather than naming accounts.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from xglass import hashing
from xglass.sources import SourceError, _session, fetch_image, fetch_profile

# A spread of well-known public accounts: brands and projects (flat logos),
# organisations (mixed), and media (photographic). Classified by measurement
# below, not by this grouping.
POOL = [
    "github", "python", "docker", "mozilla", "nasa", "wikipedia", "nodejs",
    "reactjs", "rustlang", "golang", "kubernetesio", "gitlab", "figma",
    "vercel", "cloudflare", "stripe", "linux", "debian", "ubuntu", "raspberry_pi",
    "arstechnica", "verge", "wired", "newscientist", "nature", "sciencemagazine",
    "bbcworld", "reuters", "apnews", "guardian", "espn", "nba", "fifacom",
    "spotify", "netflix", "playstation", "xbox", "nintendo", "steam_games",
    "blender", "krita", "godotengine", "unity", "unrealengine",
    # Accounts that typically run a photograph rather than a mark.
    "natgeo", "nasahubble", "history", "museummodernart", "tate", "britishmuseum",
    "smithsonian", "nytimes", "washingtonpost", "TheEconomist", "AP", "afp",
    "gettyimages", "unsplash", "500px", "magnumphotos", "leica_camera",
    "nikonusa", "canonusa", "sonyalpha", "fujifilm_x", "natgeotravel",
    "earthpix", "amazingnature", "wildlifephoto", "oceanx", "bbcearth",
]


def flatness(img: Image.Image) -> float:
    """How little fine detail an image carries.

    Flat artwork — logos, cartoons, generated collection avatars — has large
    areas of constant colour and hard edges. Photographs have texture
    everywhere. Local variance separates them without needing a model.
    """
    grey = np.asarray(img.convert("L").resize((128, 128), Image.Resampling.LANCZOS),
                      dtype=np.float64)
    dy, dx = np.gradient(grey)
    detail = np.sqrt(dx ** 2 + dy ** 2)
    # Share of the image with essentially no local detail.
    return float((detail < 3.0).mean())


def collect():
    session = _session()

    def one(handle):
        try:
            profile = fetch_profile(handle, session)
            if not profile or not profile.avatar_url:
                return None
            return handle, fetch_image(profile.avatar_url, session)
        except (SourceError, Exception):
            return None

    with ThreadPoolExecutor(6) as pool:
        return [r for r in pool.map(one, POOL) if r is not None]


def main() -> int:
    print(f"fetching {len(POOL)} public avatars...")
    avatars = collect()
    if len(avatars) < 8:
        print(f"only {len(avatars)} resolved — not enough to calibrate")
        return 1

    scored = [(h, img, flatness(img)) for h, img in avatars]
    scored.sort(key=lambda r: -r[2])
    vals = np.array([f for _, _, f in scored])
    print("flatness distribution: " + "  ".join(
        f"p{q}={np.percentile(vals, q):.2f}" for q in (5, 25, 50, 75, 95)))
    # Split at the median so both classes are populated, rather than at a
    # number picked in advance.
    cut = float(np.median(vals))
    flat = [(h, i) for h, i, f in scored if f >= cut]
    rich = [(h, i) for h, i, f in scored if f < cut]

    print(f"resolved {len(avatars)} — {len(flat)} flat artwork, {len(rich)} photographic")
    print(f"(flatness = share of the image with no local detail; cut at {cut})\n")

    print(f"{'CLASS':<14}{'PAIRS':>7}{'MIN':>6}{'p05':>6}{'MEDIAN':>8}   VERDICT")
    print("-" * 68)

    overall_min = 256
    closest = {}
    for label, group in (("photographic", rich), ("flat artwork", flat)):
        if len(group) < 3:
            print(f"{label:<14}{'too few':>7}")
            continue
        # Distance from each avatar's full reference set to every other avatar:
        # exactly what the scanner does, so the numbers are comparable.
        pairs = []
        refs = {h: hashing.reference_set(img) for h, img in group}
        for h, _ in group:
            for other_h, other_img in group:
                if h == other_h:
                    continue
                pairs.append((hashing.distance(refs[h], hashing.phash(other_img)),
                              h, other_h))
        pairs.sort()
        closest[label] = pairs[:6]
        arr = np.array([d for d, _, _ in pairs])
        lo = int(arr.min())
        overall_min = min(overall_min, lo)
        verdict = ("clear" if lo > hashing.DEFAULT_THRESHOLD + 20
                   else "TIGHT" if lo > hashing.DEFAULT_THRESHOLD
                   else "FALSE POSITIVES")
        print(f"{label:<14}{len(arr):>7}{lo:>6}{int(np.percentile(arr, 5)):>6}"
              f"{int(np.median(arr)):>8}   {verdict}")

    print(f"\nthreshold in use: {hashing.DEFAULT_THRESHOLD}")
    print(f"closest unrelated pair anywhere in the pool: {overall_min}")
    if overall_min <= hashing.DEFAULT_THRESHOLD:
        print("=> the threshold admits false positives for at least one avatar class")
    else:
        print(f"=> margin of {overall_min - hashing.DEFAULT_THRESHOLD} bits above the threshold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
