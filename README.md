<div align="center">

# XGlass

**X-ray for X.** Find accounts that copied your profile picture *and* your name.

*Read [what works and what doesn't](docs/FINDINGS.md) before trusting any tool
for this, including this one.*

[![tests](https://github.com/AIEngineerX/XGlass/actions/workflows/tests.yml/badge.svg)](https://github.com/AIEngineerX/XGlass/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![no API key](https://img.shields.io/badge/API%20key-not%20required-brightgreen.svg)](#what-it-talks-to)

</div>

![The XGlass results page](docs/images/interface.jpg)

<div align="center"><sub>
Accounts and pictures above are invented. A screenshot of a real scan would put
real people, labelled as impersonators, into a public repository.
</sub></div>

---

## Read this first

XGlass cannot answer *"who is using my profile picture?"* Nobody can, from
outside X — no index of X avatars exists, reverse image search returns nothing
for them, and a general-purpose model with search will out-find this tool on a
one-off check.

What it does is narrower and repeatable: given a handle, it checks the lookalike
handles around that name for copies of the picture, deterministically and for
free. That covers the impersonation shape that research shows takes money, and
misses the one that steals a face and invents a new person.

[docs/FINDINGS.md](docs/FINDINGS.md) is the honest account, with the
measurements. It is the more useful half of this repository.

## Why

Impersonation on X is cheap. Copy someone's picture, copy their bio, register a
handle with a zero where an "o" should be, and you inherit enough borrowed trust
to run a scam in their replies.

X has no reverse image search over profile pictures. Neither the API nor the
site will answer "which accounts look like this picture?". Commercial brand
protection platforms solve this for enterprises with security teams and takedown
relationships. There has been nothing for a person who just wants to know who is
pretending to be them.

XGlass runs on your machine, needs no API key, and takes about a minute.

## Running it

Three ways, depending on what you are doing.

**Occasional use, no install.** Best for checking an account once.

```bash
pipx run --spec . xglass yourhandle
```

**Normal install.**

```bash
pip install -r requirements.txt
python -m xglass yourhandle          # terminal
python -m xglass serve               # web interface on http://127.0.0.1:8000
```

**Docker**, if you would rather not install Python or you want the web interface
running continuously:

```bash
docker compose up --build            # http://127.0.0.1:8000
# or a one-off scan
docker run --rm xglass python -m xglass yourhandle
```

> The compose file publishes to `127.0.0.1` deliberately. XGlass has no
> authentication, and anyone who can reach it can queue scans that make hundreds
> of upstream requests using your IP. Read [SECURITY.md](SECURITY.md) before
> exposing it.
>
> The image has not been built and run by the author. Everything it depends on
> is verified, but if it fails, that is a bug worth reporting.

Give it a handle and it will fetch that account's picture, enumerate the
lookalike handles around its name, fingerprint every candidate picture it finds,
score the matches on how much of the real identity they reproduce, then compare
candidates against each other to surface coordinated clusters.

You get a ranked list. Every row shows exactly what that account copied.

## How it works

**Perceptual hashing, not file hashing.** Each picture becomes a 256-bit
fingerprint of its coarse light and dark structure rather than its pixels, so
re-saving, resizing and recolouring barely move it. In one real scan this caught
a copy six bytes different from the original, which a file hash misses entirely.

**A crop-augmented reference.** Cropping does move a perceptual hash, so the
reference is fingerprinted fourteen times: five crop levels, each mirrored, plus
two padded zoom-outs. Buying crop resistance once at build time, rather than
demanding it of a single hash at match time, is what makes the approach work at
all.

**Identity-template scoring.** A picture match is not fraud. Fan accounts use a
public figure's photo constantly. What separates an impersonator is how much of
the real account's template they reproduce (bio text, outbound link, display
name, handle shape) and what they add on top: lookalike domains, off-platform
funnels, "support" naming, a painted verification tick, a paid blue tick beside
a stolen face.

**Handle history.** An account's join date is the birthday of its numeric id,
and it does not move when the handle is sold. A 2014 account renamed last month
reads as established while being brand new as an identity. XGlass reads the
rename date from the profile and, for accounts that already matched, checks a
public archive for the handles that account previously used. "Previously
@soccerfan2011" is the receipt.

**Cluster detection.** Scored one at a time, a coordinated network reads as a set
of harmless fan accounts. The pattern exists only between candidates, so XGlass
compares them to each other as well as to the reference.

## What it catches

![What survives a copy](docs/images/transforms.png)

Measured against 20 real profile pictures. Re-encoding, rescaling, recolouring,
mirroring and light cropping are caught every time. Heavy cropping is not.

| Transform | Detected on |
|---|---|
| Identical, mirrored, re-saved, downscaled, recompressed, brightness, saturation, 5% crop, added border | 100% |
| Cropped 12% | 95% |
| Rotated 3° | 90% |
| Cropped 20% | 80% |

## What it can't do

Stated plainly, because a detection tool that oversells itself is worse than
none.

- **It matches one picture, not a face.** A different photograph of the same
  person will not be found. That needs face embeddings.
- **Heavy cropping defeats it.** A 20% crop is detected on four pictures in five,
  and a crop toward one corner reframes the image enough to miss entirely.
  Corner-anchored reference fingerprints were built and measured: they cover a
  crop at exactly the level fingerprinted and miss one two points away. This is
  the most effective evasion, and it is open.
- **The most common fake today is out of reach.** The shape that works on X in
  2026 is an exact copy of the display name, a paid blue tick, and an unrelated
  handle like `@user48291011`, found by people searching the name. XGlass finds
  accounts by permuting handles, and no permutation generates that. Feed known
  handles in through `extra_candidates` to cover it. This is the single largest
  recall gap, larger than the cropping one.
- **The margin is 6 bits of 256.** Real separation, but not much of it, and a
  larger sample would probably narrow it further.
- **The scoring weights are hand-tuned**, fitted to a small number of real scans
  rather than learned from labelled data. Treat the ranking as a guide.
- Using someone's picture is not proof of anything. XGlass shows you the
  evidence. Judging it is your job.

## Measured

![Separation between copies and unrelated pictures](docs/images/separation.png)

Every number here comes from `python -m tests.benchmark`, run against 70 real
public profile pictures. Nothing in this file is an estimate.

| | |
|---|---|
| Closest unrelated pair, 4,828 pairs | 76 / 256 |
| Median unrelated pair | 112 / 256 |
| Threshold | 70 / 256 |
| Copies crossing the threshold | 7 of 240, all heavy crops |
| Throughput | ~8 accounts/second |
| Cost | none, no API key |

An earlier version of this file claimed a 26-bit margin. That figure came from a
single scan's candidate pool rather than a representative sample, and it was
wrong. Measured properly the margin is 6 bits. Flat artwork turned out no worse
than photographs, 80 against 78 within class, which corrected a second
assumption. Re-run the benchmark against your own population before trusting any
of it.

### The finding that redirected the design

An early version searched the target's replies and mentions, on the theory that
an impersonator has to appear near their victim to be seen. Measurement
destroyed it. Twelve of fourteen confirmed matches, including every high-reach
account, never appeared in a reply sweep.

Impersonators do not reply to the victim. They squat the victim's name-space and
reach the audience through search, follows and DMs. Discovery is enumeration,
and the rest of the design follows from that.

![Discovery recall against scan depth](docs/images/discovery-recall.png)

## Documentation

| | |
|---|---|
| **[docs/FINDINGS.md](docs/FINDINGS.md)** | **What works, what doesn't, and why — start here** |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | How matching and scoring work, and how they were calibrated |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Module layout and data flow |
| [docs/RESPONSIBLE-USE.md](docs/RESPONSIBLE-USE.md) | What this tool must not be used for |
| [SECURITY.md](SECURITY.md) | Threat model, hardening, reporting a vulnerability |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to work on it |
| [CHANGELOG.md](CHANGELOG.md) | What changed, and what was corrected |

## What it talks to

**No API key, no login, no account.** XGlass reads only public data, and it
contacts exactly three hosts. Nothing else is reachable: the allowlist is
enforced on every redirect hop, ports are pinned to 443, and two of the three are
restricted to specific paths.

| Host | What for | When |
|---|---|---|
| `api.fxtwitter.com` | Public profile fields: name, bio, links, follower count, join date, verification, avatar and banner URLs, handle-rename count | Once per candidate |
| `pbs.twimg.com` | The pictures themselves, from X's own CDN | Once per candidate |
| `api.memory.lol` | Handles an account was previously observed using | Only for accounts that already matched |

`api.fxtwitter.com` is [FixTweet](https://github.com/FixTweet/FixTweet)'s public
API. It is a volunteer scrape of X rather than an X service, so XGlass treats it
as untrusted input: bodies are capped before parsing, the body's own status code
is honoured, and a suspended account raises rather than being reported as
missing. A suspended impersonator returned as "not found" would read as clean.

[`api.memory.lol`](https://github.com/travisbrown/memory.lol) is a public archive
of observed X handle history. It is queried for matches only, so it sees a
handful of account ids per scan rather than every handle guessed, and its
failures are swallowed because history is an enrichment rather than a
requirement. **If you would rather not contact it, remove it from `ALLOWED` in
`xglass/sources.py`** and handle history simply returns empty.

Both are free community services. XGlass rate-limits itself to 12 requests per
second and you should not raise that. If you need volume, swap in a paid X data
provider: the source interface is two functions, described in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Nothing is stored between scans, no scan history is kept, and no credential is
ever asked for or handled.

## Requirements

Python 3.10 or newer, plus `Pillow`, `numpy` and `requests`. The web interface
also needs `fastapi`, `uvicorn`, `jinja2` and `python-multipart`.

## Licence

MIT. See [LICENSE](LICENSE).
