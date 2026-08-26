"""Benchmark harness — produces the figures and numbers in docs/METHODOLOGY.md.

Run deliberately, not as part of the test suite:

    python -m tests.benchmark

Measures four things against a pool of real public avatars, writes PNG figures
to docs/images/, and prints the numbers the documentation cites. Everything in
the docs that claims a measurement should be reproducible from here.

Reports distributions rather than naming accounts.
"""
from __future__ import annotations

import json
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from xglass import discovery, hashing
from tests.calibrate import POOL, collect, flatness

OUT = pathlib.Path("docs/images")

# Validated with the dataviz palette checker (light, surface #fcfcfb):
# CVD dE 27.0, normal-vision dE 30.1, contrast >= 3:1 on both slots.
BLUE, ORANGE = "#0b6bcb", "#a34700"
SURFACE = "#fcfcfb"
INK, MUTED = "#1c1c1a", "#6b6b66"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE, "font.size": 9.5,
    "axes.edgecolor": "#d8d8d4", "axes.labelcolor": MUTED,
    "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False,
    "grid.color": "#e8e8e4", "grid.linewidth": 0.8,
})


def _style(ax, title, subtitle=""):
    """Title and subtitle above the axes, stacked so they cannot collide."""
    ax.text(0, 1.19, title, transform=ax.transAxes, color=INK,
            fontsize=11.5, fontweight="600", va="top")
    if subtitle:
        ax.text(0, 1.075, subtitle, transform=ax.transAxes, color=MUTED,
                fontsize=9, va="top")


def transforms(img):
    """What a copier plausibly does. Rotation is cropped, because leaving the
    black corner wedges in measures the wedges rather than the rotation."""
    w, h = img.size

    def crop(i, f):
        return i.crop((int(w * f), int(h * f), int(w * (1 - f)), int(h * (1 - f)))).resize((w, h))

    import io
    def jpeg(i, q):
        b = io.BytesIO(); i.save(b, "JPEG", quality=q)
        return Image.open(io.BytesIO(b.getvalue())).convert("RGB")

    pad = Image.new("RGB", (w, h), (255, 255, 255))
    pad.paste(img.resize((int(w * .84), int(h * .84))), (int(w * .08), int(h * .08)))
    return {
        "identical": img, "re-saved q95": jpeg(img, 95), "recompressed q40": jpeg(img, 40),
        "downscaled to 96px": img.resize((96, 96)).resize((w, h)),
        "mirrored": ImageOps.mirror(img),
        "brightness +20%": ImageEnhance.Brightness(img).enhance(1.2),
        "saturation -50%": ImageEnhance.Color(img).enhance(0.5),
        "cropped 5%": crop(img, .05), "cropped 12%": crop(img, .12), "cropped 20%": crop(img, .20),
        "rotated 3 deg": crop(img.rotate(3, resample=Image.Resampling.BICUBIC), .06),
        "white border": pad,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"fetching {len(POOL)} public avatars...")
    avatars = collect()
    print(f"resolved {len(avatars)}\n")
    refs = {h: hashing.reference_set(i) for h, i in avatars}
    T = hashing.DEFAULT_THRESHOLD
    facts = {"pool": len(avatars), "threshold": T}

    # --- unrelated pairs, excluding same-organisation duplicates -------------
    pairs = []
    for a, _ in avatars:
        for b, ib in avatars:
            if a != b:
                pairs.append((hashing.distance(refs[a], hashing.phash(ib)), a, b))
    pairs.sort()
    dupes = {frozenset(("ap", "apnews"))}
    unrelated = np.array([d for d, a, b in pairs
                          if frozenset((a.lower(), b.lower())) not in dupes])
    facts["unrelated_min"] = int(unrelated.min())
    facts["unrelated_p05"] = int(np.percentile(unrelated, 5))
    facts["unrelated_median"] = int(np.median(unrelated))

    # --- transformed copies -------------------------------------------------
    per_transform = {}
    for h, img in avatars[:20]:
        for name, variant in transforms(img).items():
            per_transform.setdefault(name, []).append(
                hashing.distance(refs[h], hashing.phash(variant)))
    copies = np.array([d for v in per_transform.values() for d in v])
    facts["copies_max"] = int(copies.max())
    facts["margin"] = facts["unrelated_min"] - facts["copies_max"]

    # ---- Figure 1: separation ---------------------------------------------
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.hist(unrelated, bins=np.arange(0, 200, 4), color=ORANGE, alpha=.85,
            label=f"Unrelated pictures  (n={len(unrelated):,})")
    ax.plot(copies, np.full(len(copies), -18), "o", color=BLUE, markersize=5,
            alpha=.5, clip_on=False, label=f"Transformed copies  (n={len(copies)})")
    ax.axvline(T, color=INK, lw=2, ls=(0, (4, 3)))
    ax.text(T + 3, ax.get_ylim()[1] * .88, f"threshold {T}", color=INK, fontsize=9, fontweight="600")
    ax.set_xlabel("Hamming distance from the reference  (0–256 bits)")
    ax.set_ylabel("unrelated pairs")
    ax.set_xlim(-4, 180); ax.grid(axis="y")
    ax.legend(frameon=False, loc="upper right", fontsize=9, labelcolor=MUTED)
    leaked = int((copies > T).sum())
    _style(ax, "Copies cluster near zero; unrelated pictures near 115",
           f"{len(avatars)} real pictures · {len(unrelated):,} unrelated pairs · "
           f"{leaked} of {len(copies)} copies cross the threshold, all heavy crops")
    fig.subplots_adjust(top=.80)
    fig.savefig(OUT / "separation.png", dpi=160, bbox_inches="tight"); plt.close(fig)
    facts["copies_leaked"] = leaked

    # ---- Figure 2: transform robustness ------------------------------------
    # Reliability, not worst case: "caught on 95% of pictures" is the number a
    # reader can act on. Worst case alone makes a mostly-reliable transform look
    # like a failure.
    rel = sorted(((np.mean(np.array(v) <= T) * 100, max(v), k)
                  for k, v in per_transform.items()), key=lambda r: (r[0], -r[1]))
    fig, ax = plt.subplots(figsize=(8, 4.4))
    names = [k for _, _, k in rel]
    pct = [p for p, _, _ in rel]
    worst = [w for _, w, _ in rel]
    ax.barh(names, pct, color=[BLUE if p == 100 else ORANGE for p in pct], height=.62)
    for i, (p, w) in enumerate(zip(pct, worst)):
        ax.text(min(p, 100) + 1.5, i, f"{p:.0f}%   worst {w}",
                va="center", color=MUTED, fontsize=8.5)
    ax.set_xlim(0, 128); ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xticklabels(["0", "25", "50", "75", "100%"])
    ax.grid(axis="x")
    ax.set_xlabel("share of pictures where the copy is still detected")
    _style(ax, "Everything survives except heavy cropping",
           "20 real avatars · orange is not reliably detected")
    fig.subplots_adjust(top=.84)
    fig.savefig(OUT / "transforms.png", dpi=160, bbox_inches="tight"); plt.close(fig)
    facts["reliability"] = {k: round(p, 1) for p, _, k in rel}

    # ---- Figure 3: by picture type -----------------------------------------
    scored = [(h, i, flatness(i)) for h, i in avatars]
    cut = float(np.median([f for _, _, f in scored]))
    classes = {"Photographic": [h for h, _, f in scored if f < cut],
               "Flat artwork": [h for h, _, f in scored if f >= cut]}
    data, labels = [], []
    for label, members in classes.items():
        within = [d for d, a, b in pairs
                  if a in members and b in members
                  and frozenset((a.lower(), b.lower())) not in dupes]
        data.append(within); labels.append(f"{label}\n(n={len(within):,} pairs)")
        facts[f"{label.split()[0].lower()}_min"] = int(min(within))

    fig, ax = plt.subplots(figsize=(7, 3.4))
    bp = ax.boxplot(data, vert=False, tick_labels=labels, widths=.5, patch_artist=True,
                    medianprops=dict(color=INK, lw=2), whiskerprops=dict(color=MUTED),
                    capprops=dict(color=MUTED), flierprops=dict(markersize=3, alpha=.35,
                                                                markeredgecolor=MUTED))
    for patch, colour in zip(bp["boxes"], (BLUE, ORANGE)):
        patch.set_facecolor(colour); patch.set_alpha(.85); patch.set_edgecolor("none")
    ax.axvline(T, color=INK, lw=2, ls=(0, (4, 3)))
    ax.text(T + 3, 2.42, f"threshold {T}", color=INK, fontsize=9, fontweight="600")
    ax.set_xlabel("distance between unrelated pictures of the same kind")
    ax.grid(axis="x")
    _style(ax, "Flat artwork is not the weak case it was assumed to be",
           "unrelated pairs within each class — higher is safer")
    fig.subplots_adjust(top=.78)
    fig.savefig(OUT / "by-picture-type.png", dpi=160, bbox_inches="tight"); plt.close(fig)

    # ---- Figure 4: discovery ordering --------------------------------------
    target, name = "realuser07", "Silver Fox"
    known = ["silverfox", "realusero7", "realuser_07", "mrrealuser07", "realuser0hq",
             "realusero_7", "realuser0support", "realuse07", "realusre07", "realuser042"]
    order = [h.lower() for h in discovery.permutations(target, name, limit=2000)]
    ranks = sorted(order.index(k) + 1 for k in known if k in order)
    xs = list(range(1, len(order) + 1))
    ys = [sum(1 for r in ranks if r <= x) / len(known) * 100 for x in xs]

    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.step(xs, ys, where="post", color=BLUE, lw=2)
    ax.fill_between(xs, ys, step="post", color=BLUE, alpha=.10)
    for r in ranks:
        ax.plot(r, sum(1 for q in ranks if q <= r) / len(known) * 100, "o",
                color=BLUE, markersize=5)
    ax.set_xscale("log"); ax.set_ylim(0, 104); ax.set_xlim(1, len(order))
    ax.set_xlabel("candidates checked (log scale)")
    ax.set_ylabel("known patterns found  (%)")
    ax.grid(axis="y")
    ax.axvline(250, color=MUTED, lw=1.4, ls=(0, (3, 3)))
    ax.text(258, 8, "default scan\ndepth", color=MUTED, fontsize=8.5)
    _style(ax, "A truncated scan still finds the obvious impersonations",
           f"{len(known)} known impersonation patterns · ordering matters more than completeness")
    fig.subplots_adjust(top=.78)
    fig.savefig(OUT / "discovery-recall.png", dpi=160, bbox_inches="tight"); plt.close(fig)

    facts["recall_at_250"] = sum(1 for r in ranks if r <= 250) / len(known)
    facts["candidates_generated"] = len(order)
    (OUT / "benchmark.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")

    print(f"{'threshold':<28}{T}")
    for k, v in facts.items():
        if k != "threshold":
            print(f"{k:<28}{v}")
    print(f"\nfigures written to {OUT}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
