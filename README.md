<div align="center">

# XGlass

**X-ray for X.** Find the accounts wearing someone else's face.

`alpha` · `MIT` · `python 3.10+` · `no API key`

*Give it an X account. It searches the lookalike handles around that name,
compares every profile picture it finds, and shows you which accounts are
copying the identity — and which are just fans.*

</div>

---

## Why

Impersonation on X is cheap and effective. Copy someone's picture, copy their
bio, register a handle with a zero where an "o" should be, and you inherit
enough borrowed trust to run a scam in their replies.

X has no reverse image search over profile pictures. Neither the API nor the
site will answer *"which accounts look like this picture?"*. Commercial brand
protection platforms solve this for enterprises with security teams and
takedown relationships. There has been nothing for a person who just wants to
know who is pretending to be them.

XGlass is that. It runs on your machine, needs no API key, and takes about a
minute.

## What it does

```bash
pip install -r requirements.txt
python -m xglass serve          # web interface on http://127.0.0.1:8000
python -m xglass yourhandle     # or straight from the terminal
```

Give it a handle. It will:

1. **Fetch the reference** — that account's current profile picture, or one you
   upload if you want to search for an older one.
2. **Enumerate the name-space** — lookalike spellings, separator insertions,
   stems, affixes, and numbered variants of the handle and display name.
3. **Fingerprint every candidate's picture** and compare.
4. **Score what matches** on how much of the real account's identity it
   reproduces, and what it adds on top.
5. **Compare candidates to each other** to surface coordinated clusters.

You get a ranked list, each row showing exactly what that account copied.

## What makes it work

**Perceptual hashing, not file hashing.** Each picture becomes a 256-bit
fingerprint of its coarse light and dark structure rather than its pixels, so
re-saving, resizing and recolouring barely move it. In testing this caught a
copy six bytes different from the original — a file hash misses that entirely.

**A crop-augmented reference.** Cropping *does* move a perceptual hash, so the
reference is fingerprinted at five crop levels, mirrored, and padded — fourteen
fingerprints, computed once. A 12% crop sits at 24/64 bits against a single
hash, inside the noise floor, but at 4/64 against the set. This one change is
what makes the approach viable.

**Identity-template scoring.** A picture match alone is not fraud; fan accounts
use a public figure's photo constantly. What separates an impersonator is how
much of the real account's template they reproduce — bio text, outbound link,
display name, handle shape — and what they add: lookalike domains, chat
funnels, "support" naming, an account registered last week.

**Cluster detection.** Scored one at a time, a coordinated network reads as a
set of harmless fan accounts. The pattern exists only *between* candidates, so
XGlass compares them to each other as well as to the reference.

## What it can't do

Stated plainly, because a detection tool that oversells itself is worse than
none.

- **It matches one picture, not a face.** A different photograph of the same
  person will not be found. That needs face embeddings.
- **It searches a name-space, not all of X.** An impersonator using an
  unrelated handle and display name is invisible to enumeration. Feed known
  handles in via `extra_candidates` to cover that.
- **The scoring weights are hand-tuned**, not learned from labelled data, and
  have been validated against a small number of real scans. Treat the ranking
  as a guide, not a verdict.
- **Off-centre cropping defeats it.** A copy cropped toward one corner reframes
  the picture enough that the fingerprint no longer matches. Fingerprinting the
  reference at corner-anchored windows was tried and measured: it covers a crop
  at exactly the level fingerprinted and misses one two points away. This is the
  most effective evasion against XGlass, and it is open.
- **The margin is 6 bits.** Across 70 real avatars the closest unrelated pair
  sits at 76, against a threshold of 70. That is real separation but not much of
  it, and a larger sample would likely narrow it. Members of a single generated
  NFT collection are far more alike than anything in that sample and remain
  unmeasured — treat a scan of one as unreliable.
- **Using someone's picture is not proof of anything.** XGlass shows you the
  evidence. Judging it is your job.

## Measured

From real scans against live accounts:

| | |
|---|---|
| Picture matches found in one scan | 14 |
| Confirmed correct by visual inspection | 14 / 14 |
| False positives in that scan | 0 |
| Closest unrelated pair, 70 real avatars | 76/256 |
| Threshold | 70/256 |
| Throughput | ~8 accounts/second |
| Cost | none — no API key required |

**The margin is narrow and an earlier claim here was wrong.** A previous version
of this README cited a 26-bit gap, taken from a single scan's candidate pool —
not a representative sample. Measured across 70 unrelated public avatars, the
closest unrelated pair sits at **76**, so the real separation is 70 versus 76: a
**6-bit window** in a 256-bit space. Flat artwork is not worse than photographs
here (80 vs 78 within class), which also corrected an assumption. Re-run
`python -m tests.calibrate` against your own population before trusting any of
it.

**The finding that redirected the whole design:** an early version searched the
target's replies and mentions, on the theory that an impersonator has to appear
near their victim to be seen. Measurement destroyed it — **12 of 14 confirmed
matches, including every high-reach account, never appeared in a reply sweep.**
Impersonators do not reply to the victim. They squat the victim's name-space
and reach the audience through search, follows and DMs. Discovery is
enumeration, and everything else follows from that.

## Documentation

- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — how matching and scoring work, and how they were calibrated
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — module layout and data flow
- [docs/RESPONSIBLE-USE.md](docs/RESPONSIBLE-USE.md) — what this tool must not be used for
- [SECURITY.md](SECURITY.md) — threat model, hardening, and reporting a vulnerability
- [CONTRIBUTING.md](CONTRIBUTING.md) — how to work on it

## Data sources

XGlass reads only public profile data, through
[fxtwitter](https://github.com/FixTweet/FixTweet)'s public API, and fetches
pictures from X's own CDN. No API key, no login, no scraping of anything
private.

That API is a volunteer scrape of X, not an X service, and it is treated as
untrusted input: response bodies are capped before parsing, the body's own
status code is honoured, and a suspended account raises rather than being
reported as missing — a suspended impersonator returned as "not found" would
read as clean.

`api.fxtwitter.com` is a free community service. Be considerate: XGlass
rate-limits itself to 12 requests per second by default, and you should not
raise that. If you are running scans at volume, use a paid X data provider
instead — the source interface is small and easy to swap.

## Requirements

Python 3.10+, `Pillow`, `numpy`, `requests`, and for the web interface
`fastapi`, `uvicorn`, `jinja2`, `python-multipart`.

## Licence

MIT — see [LICENSE](LICENSE).
