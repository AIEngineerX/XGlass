# Finding stolen profile pictures on X: what works, what doesn't, and why

An account of trying to answer one question — *"who else is using my profile
picture?"* — and finding that the useful half of it is unanswerable from
outside the platform.

Everything below is measured. Where a number came from a biased sample, it says
so, including the one that misled the design for most of a day. Reproduce any of
it with `python -m tests.benchmark` and `python -m tests.calibrate`.

---

## The short version

**You cannot search X by picture.** No index of X avatars exists outside X, the
reverse-image engines do not have one, and building one is a six-figure crawler.
Three independent methods returned nothing.

**You can search by name, and it works** — for the population that copies the
name, which the research says is the population that takes money.

**The gap between those two sentences is the whole problem.** An impersonator
who takes your picture but not your name is invisible, and there is no technique
short of owning the platform's index that changes that.

---

## 1. Picture-first search does not work

The obvious approach: take the picture, reverse-image search it, get accounts.

Measured against a real avatar with 14 known copies on X:

| Engine | Returned | X accounts | Live X accounts |
|---|---|---|---|
| TinEye (85.5B images) | 5 results | 1 | 0 — it was deleted |
| Yandex | ~15 image URLs | 1 image URL | 0 — no attributable handle |

TinEye's single X result was a dead 2022 account. Yandex surfaced one
`pbs.twimg.com` profile image but **`pbs.twimg.com` URLs do not reverse to
handles** — you get the picture with no way to learn whose account it sits on.

Asked to do the same task independently, Grok reported: *"Reverse-imaged the
avatar on Yandex. That found the logo on the open web, not other X profile
pages,"* and *"X does not expose 'find every account using this profile
picture.'"*

**Why:** these engines index *web pages*. An X profile page is
JavaScript-rendered and crawl-restricted, and an avatar that only ever appears
as a profile picture appears on no indexable page at all.

### The paid workaround, and why it is not a fix

Face-search services are the only thing that indexes social avatars.
FaceCheck.ID does cover X and has a documented API at roughly $0.30 per search.
PimEyes explicitly does not search social media.

It is a narrower fix than it sounds:

- It matches faces. A logo, a cartoon, an NFT or a group shot returns
  nothing, and those are a large share of X avatars.
- Recall on X is reportedly poor because X avatars are small and heavily
  compressed.
- It is a biometric search service registered in Belize and paid in
  cryptocurrency. Pointing it at arbitrary people raises GDPR Article 9
  obligations it is not built to satisfy.

Technically available. Not something to build a public tool on top of.

---

## 2. Perceptual hashing works, with a smaller margin than expected

Given a candidate list from somewhere else, comparing pictures is solved. A
256-bit DCT perceptual hash separates copies from unrelated pictures reliably.

**But not by much.** Measured across **70 real public avatars, 4,828 pairs**:

| | Distance |
|---|---|
| Closest genuinely unrelated pair | 76 |
| 5th percentile | 100 |
| Median | 112 |
| Threshold in use | 70 |

Six bits of margin in a 256-bit space. A larger sample would likely narrow it.

Flat artwork turned out **no worse** than photographs — 80 against 78 within
class — which contradicted the assumption that logos and cartoons would be the
weak case.

### The trap in that measurement

The raw minimum came back at 16, which looks like a catastrophic false
positive. It was two accounts of the same organisation sharing a logo: a *true*
positive.

**A false-positive rate computed without checking whether the close pairs are
genuinely unrelated is meaningless.** Any calibration harness for this needs to
print its closest pairs for inspection, not just the statistic.

---

## 3. Crop augmentation is what makes hashing viable, and it has a hard edge

Perceptual hashing survives re-encoding, rescaling, recolouring and mirroring.
It does not survive cropping, because cropping changes the framing the hash
describes.

Against a single reference hash, a 12% crop lands at 24 of 64 bits while the
nearest unrelated picture sits at 28. The copy is closer to the noise floor than
a stranger is. Unusable.

The fix is to fingerprint the reference at multiple crop levels, mirrored,
plus padded zoom-outs — fourteen fingerprints computed once. Same transform set:

| | Single hash | Augmented set |
|---|---|---|
| Worst clone | 24 | 6 |
| Nearest unrelated | 28 | 20 |
| Usable gap | 4 | 14 |

Crop resistance is bought once at build time rather than demanded of a single
hash at match time. This is the only reason the approach works at all.

### What it survives, measured on 20 real avatars

| Transform | Detected on | Worst distance |
|---|---|---|
| Identical, mirrored | 100% | 0 |
| Cropped 5% | 100% | 8 |
| Re-saved q95, downscaled to 96px, saturation −50% | 100% | 10 |
| Brightness +20% | 100% | 16 |
| Recompressed q40 | 100% | 24 |
| White border added | 100% | 50 |
| Cropped 12% | 95% | 74 |
| Rotated 3° | 90% | 78 |
| Cropped 20% | 80% | 98 |

Earlier figures from synthetic fixtures were flattering. Against real pictures,
**cropping is the weak spot and everything else is solved.**

A 20% crop reaching 98 is past the nearest unrelated pair at 76, so no usable
threshold catches it. That is a limit of the method, not a tuning problem.

### Off-centre crops: the coverage is islands, not a range

A copier crops toward the subject's face, taking more from one side. Corner
crops sit at 116–120 — missed entirely.

Adding corner-anchored fingerprints fixes it **exactly at the level
fingerprinted**: a 10% corner crop matches at distance 0, and a 14% one at 116.
Centred crops interpolate between levels because only the scale changes;
off-centre crops reframe different content, so they do not.

More fingerprints buy narrow islands that a real crop will rarely land on. This
is the most effective evasion available and it remains open. Closing it needs a
translation-tolerant descriptor, not more hashes.

### Every added fingerprint costs margin

Black-padded variants improved letterbox detection from 44 to 10 — and pulled an
unrelated dark image to within two bits of the threshold. A black border
dominates the DCT.

The general rule: **each reference variant is another surface an unrelated
picture can match against.** Coverage and false positives trade directly.

---

## 4. The measurement that misled the design

Early on, name-space enumeration produced 14 confirmed copies. A seven-day sweep
of the target's replies and mentions contained only 2 of them.

That was recorded as a finding: *impersonators do not reply to their victim,
they squat the name-space.* The entire discovery design followed from it.

**It is selection bias.** The 14 were found *by name-space enumeration*, then
checked for presence in replies. Of course they were mostly absent — the sample
was selected for the property being tested. It says nothing about whether
impersonators appear in timelines generally, and celebrity giveaway reply-spam
is a large documented population that does exactly that.

The number was real. The conclusion drawn from it was not, and every design
decision after it inherited the error. **A measurement that confirms the approach you already chose
deserves more suspicion than one that contradicts it.**

---

## 5. What name-space enumeration actually reaches

It works, for a specific population.

Generating homoglyphs, multi-character confusables (`rn`/`m`, `vv`/`w`),
separator insertion and removal, stems, affixes, tail substitution and
edit-distance-1 typos reached **5 of 6 known real impersonators within 357
candidates**. The sixth used a random suffix unrelated to the handle and is not
reachable by any enumeration.

Two patterns that came directly from real misses:

- **Stems matter.** Real impersonator handles were built on the target handle
  with its *last character dropped*, not on the whole handle.
- **Case does not.** X handles are case-insensitive, so generating both `...O_7`
  and `...o_7` doubles the search space for spellings that resolve identically.

The research says this population is the one that matters financially. Nguyen et
al. (USENIX Security 2025) studied 181 payment-reroute attacks: every
impersonator with a visible avatar used the identical profile picture *and* the
identical display name, and 91% of handles were edit-distance 1 from the
victim.

But it is a slice. It cannot reach an account whose handle and display name have
nothing to do with the target, and per the same tooling's own documentation,
copied display name plus a random handle is the commonest shape on X today.

---

## 6. A general model beat a purpose-built tool

Given the same target and the same task, an LLM with search and vision found
**18+ accounts using the reference mark**, including ones with 334k, 127k and
29k followers. The purpose-built scanner found 1.

Two reasons, both instructive:

1. **It searched display names**, not handle permutations — `"octocat github"`,
   `"github trending"`. That is the channel enumeration cannot reach.
2. **Vision beats hashing for variants.** It caught recoloured, restyled and
   mascot-variant pictures that a perceptual hash structurally cannot, and
   reported its own confidence honestly where the picture was only *derived*
   from the original.

What it could not do: return the same answer twice. Across runs in the same
session, the same query returned different candidate sets — fine for a
one-off look, fatal for monitoring.

**The honest split:** for a single check, ask a model. For anything repeated,
deterministic and auditable, you need the fixed pipeline. Neither is a
replacement for the other, and the model wins the case most people actually
have.

---

## 7. Data sources, measured

| Source | Cost | Notes |
|---|---|---|
| `api.fxtwitter.com` | Free | 8.5 accounts/sec, no key. Volunteer scrape, not an X service. v2 exposes handle-rename dates. |
| `pbs.twimg.com` | Free | X's CDN. Rewrite `_normal` (48px) to `_400x400` or you hash a thumbnail. |
| `api.memory.lol` | Free | Observed handle history. Partial by nature — empty means "not archived", never "never renamed". |
| `unavatar.io` | Free | **429s on uncached handles.** Serves cached celebrities fine, fails on exactly the novel accounts that matter. |
| LLM with X search | ~$0.18/run | Real reach, non-repeatable. |
| `twitterapi.io` | $0.18/1k profiles | Deterministic, paginated. |
| Official X API | $0.010/profile | 55× the third-party rate. |
| FaceCheck.ID | ~$0.30/search | Only thing indexing social avatars. Faces only. Legal grey zone. |

`unavatar.io` is the cautionary one: it looks like it works right up until you
scan accounts nobody has looked up before, which is the entire point.

---

## 8. Two platform facts that frame all of this

**X has the rule and not the detection.** The April 2025 authenticity policy
bans stolen, stock and AI profile photos used to deceive, and says parody and
fan accounts must not use an identical avatar. There is no duplicate check when
an avatar is uploaded. Enforcement is a complaint queue.

**The problem is trivial for the platform and near-impossible for everyone
else.** X could perceptual-hash every avatar at upload and flag collisions in
milliseconds; it has the index by definition. Everyone outside has to
reconstruct an index they can never have. That asymmetry is why TinEye, Yandex,
a general-purpose model and a purpose-built scanner all hit the same wall from
four directions.

---

## 9. If you are attempting this

- **Do not start with reverse image search.** It returns nothing for X. Measured
  three ways.
- **Do fingerprint the reference at multiple crops.** Without it the method does
  not clear its own noise floor.
- **Calibrate against real avatars, not synthetic ones**, and print your closest
  pairs so you can tell a true positive from a false one.
- **Expect ~6 bits of margin**, not the comfortable gap a small biased sample
  will suggest.
- **Discovery is the product.** Hashing is solved; where candidates come from is
  the entire difficulty, and one channel is never enough.
- **Be suspicious of measurements that confirm your design.** The one that cost
  the most here did exactly that.
- **A picture match is not fraud.** Fan and community accounts use a public
  figure's photo constantly. What separates an impersonator is accumulation —
  the picture *and* the bio *and* a lookalike handle *and* a link somewhere the
  real account does not go.

---

## What the code in this repository is

A working implementation of sections 2, 3 and 5: crop-augmented perceptual
hashing, name-space enumeration, and identity-template scoring, with the
harnesses that produced every number above.

It is not a general answer to "who is using my picture", and the sections
above explain why no such answer exists outside X. Treat it as the experiment
that produced the findings, and as a starting point if you have a candidate
source it does not.
