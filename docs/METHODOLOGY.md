# Methodology

How XGlass decides that two pictures are the same, and that an account is
impersonating another.

Every number and figure below is produced by `python -m tests.benchmark`, run
against a pool of real public profile pictures. Where something is a judgement
call rather than a measurement, it says so. Where an earlier claim turned out to
be wrong, the correction is left visible rather than quietly edited out.

---

## 1. Fingerprinting a picture

Each image is reduced to a **256-bit DCT perceptual hash**:

1. Convert to greyscale and resize to 64×64.
2. Apply a 2-D discrete cosine transform.
3. Keep the top-left 16×16 block: the lowest spatial frequencies, which encode
   coarse light and dark structure rather than detail.
4. Compare each coefficient to the median of the block and emit one bit.

The DC term is excluded from the median. Without that, a flat image degenerates
into a hash of all ones and collides with every other flat image.

Similarity is Hamming distance: the number of differing bits, 0 to 256.

### Why not a file hash

A file hash answers "are these the same bytes", which is not the question.
In one real scan an impersonator's copy was **six bytes** different from the
original — re-encoded once on upload. MD5 and SHA miss it completely.
Perceptual distance: **0**.

### Why 256 bits and not 64

Both discriminate equally well: the relative gap between matches and
non-matches held at roughly 23% of the bit width at 64, 144 and 256 bits. The
difference is collision probability at scale. At 64 bits with a proportionate
threshold, random collision probability is around 4×10⁻⁷; at 256 bits it is
around 10⁻¹⁰. Same accuracy, three orders of magnitude fewer false alarms
across a large sweep, for negligible extra cost.

---

![Separation between copies and unrelated pictures](images/separation.png)

## 2. The crop-augmented reference

Perceptual hashing survives re-encoding, rescaling, brightness and saturation
shifts, and small rotations. It does **not** survive cropping, because cropping
changes the framing the hash describes.

Measured against a single reference hash (64-bit, for readability):

| Transform | Distance |
|---|---|
| Re-saved at quality 95 | 0 |
| Recompressed at quality 40 | 0 |
| Downscaled to 96px and back | 0 |
| Brightness +20% | 0 |
| Saturation −50% | 0 |
| Rotated 3° | 6 |
| Cropped 5% | 12 |
| White border added | 16 |
| **Cropped 12%** | **24** |
| Mirrored | 32 |
| *Nearest unrelated avatar* | *28* |

A 12% crop at 24 sits **inside** the noise floor — closer than a genuinely
different picture at 28. Unusable.

The fix is to move the work to reference-build time. The reference is
fingerprinted **fourteen times**: at crop levels 0/5/10/16/22%, each mirrored,
plus two padded zoom-outs, each mirrored. A candidate is compared against all
fourteen and scored on the closest.

The same transform set, against the augmented reference:

| | Single hash | Augmented set |
|---|---|---|
| Worst clone distance | 24 | **6** |
| Nearest unrelated | 28 | **20** |
| Usable gap | 4 | **14** |

Crop resistance is bought once, cheaply, instead of being demanded of a single
hash at match time. This is the change that makes the whole approach work, and
it is protected by a regression test for that reason, it looks like redundant
computation to anyone reading it later.

### What actually survives

The synthetic transform figures above are from fixtures. Against 20 real
profile pictures the picture is less flattering, and this is the honest table:

![What survives a copy](images/transforms.png)

| Transform | Detected on | Worst distance |
|---|---|---|
| Identical, mirrored | 100% | 0 |
| Cropped 5% | 100% | 8 |
| Re-saved q95, downscaled to 96px, saturation −50% | 100% | 10 |
| Brightness +20% | 100% | 16 |
| Recompressed q40 | 100% | 24 |
| White border | 100% | 50 |
| Cropped 12% | 95% | 74 |
| Rotated 3° | 90% | 78 |
| **Cropped 20%** | **80%** | **98** |

Re-encoding, rescaling, recolouring and mirroring are solved. Cropping is not.
A 20% crop reaches distance 98 on the worst picture, which no usable threshold
can reach: 98 is well past the nearest unrelated pair at 76, so admitting it
would admit unrelated pictures too. Heavy cropping is a genuine limit of the
method rather than a tuning problem.

### Why the reference set is not larger

Every variant added to the reference set is another surface an unrelated image
can match against. Two extensions were tried, measured, and rejected.

**Off-centre crops.** A copier crops toward the subject's face, taking more
from one side, and the symmetric set does not cover that, a corner-anchored
crop sits at 116-120, missed completely. Adding corner-anchored fingerprints
fixes it *exactly at the level fingerprinted*: a 10% corner crop matches at
distance 0, and a 14% one at 116. Centred crops interpolate between levels
because only the scale changes; off-centre crops reframe different content, so
they do not. The coverage is a set of narrow islands, and a real crop will
rarely land on one.

**Black letterbox padding.** Adding black-padded variants improved detection of
letterboxed copies from 44 to 10. It was dropped anyway: at the current
threshold of 70 those copies are *already* caught at 44, so the four extra
fingerprints buy nothing. (Under the old threshold of 78 they were also
actively harmful, pulling an unrelated dark image to within two bits.)

Both remain open gaps, listed under "what this cannot catch". Closing them
properly needs a translation-tolerant descriptor rather than more fingerprints.

---

## 3. The match threshold

**70 of 256 bits**, roughly 27%.

### How it was actually measured, and a correction

An earlier version of this document claimed a 26-bit margin: confirmed copies
at 0-70, nearest non-match at 104. **That number was not representative.** It
came from one scan's candidate pool, which was a narrow slice of one community,
not a cross-section of real profile pictures.

Measured properly — 68 unrelated public avatars, every pair compared through
the full reference set (`python -m tests.calibrate`):

| Class | Pairs | Closest | p05 | Median |
|---|---|---|---|---|
| Photographic | 1,190 | **78** | 98 | 112 |
| Flat artwork | 1,190 | **80** | 100 | 112 |

The closest genuinely unrelated pair *within a class* sits at **78**; across the
whole pool it is **76**. At the old threshold of 78 the margin was therefore
**negative**, not 26 bits.

One pair came back at 16 — two accounts of the same organisation sharing a
logo. That is a true positive, and it is worth stating because it is exactly
the trap this harness exists to avoid: a "false positive rate" computed without
checking whether the close pairs are genuinely unrelated is meaningless.

**70** keeps the furthest confirmed real copy (a re-crop at distance 70) while
leaving **6 bits** between it and the nearest unrelated picture at 76. That is
real separation but not much of it, and it is the honest figure. 70 is also
forced rather than chosen: anything lower drops a known real copy, anything
higher eats into the margin.

### What this implies

The true separation is **70 versus 76**, a 6-bit window in a 256-bit space. A larger avatar sample would likely find unrelated pairs closer than 78
and squeeze it further. Anyone deploying this at scale should re-run the
calibration harness against their own population rather than trusting this
number.

### The important caveat

**This threshold is calibrated for photographic profile pictures.** A
photograph has rich tonal structure, so the DCT has real signal to work with
and unrelated photographs land far apart.

Flat artwork behaves differently. Cartoon avatars, logos and generated
NFT-collection pictures share palettes, layouts and silhouettes by design.
Measurement puts the closest unrelated flat pair at **80**, marginally *further*
than the photographic figure of 78, so flat artwork is not categorically worse
across a broad sample. Within a single generated collection, however, members
are far more alike than any of these pairs, and that case remains unmeasured. Recalibrating means measuring the
distance distribution among unrelated avatars of that kind and moving the
threshold below it.

---

## 4. Scoring

A picture match is the entry condition, not the verdict. Candidates are scored
on two independent axes.

### Identity template — what they copied

| Signal | Weight |
|---|---|
| Uses the picture | 20 |
| Display name is the real account's handle | 50 |
| Display name claims the identity | 15 |
| Bio copied word-for-word | 40 |
| Bio closely copied | 18 |
| Handle is a lookalike of the real one | 35 |
| Links to the real account's website | 25 |

### Divergence — what they added

| Signal | Weight |
|---|---|
| Links to a lookalike domain | 35 |
| Funnels to a chat app | 20 |
| Poses as an official or support account | 30 |
| Account created recently | 15 |
| Few followers but claims the identity | 10 |
| Member of a cluster | 20 |

Divergence matters as much as overlap. An earlier version only measured
similarity to the real account, which scored an account linking to a
brandjacked lookalike domain as *more innocent* than one copying the real link.
A fraud detector that only looks for similarity misses the fakes whose tell is
what they add.

### Tiers, not an average

| Tier | Score |
|---|---|
| Impersonation | ≥ 110 |
| Likely impersonation | ≥ 70 |
| Suspicious | ≥ 45 |
| Uses the picture | below 45 |

An early version averaged the picture match into a single composite score and
ranked a **confirmed impersonator below harmless name-lookalikes**. Averaging
dilutes a strong signal with weak ones. Tiers cannot.

### Confidence and reach are separate

An account may be the most certain fake and the least urgent one. In one scan
the highest-confidence match had 51 followers, while the account doing real
damage had 11,000 and scored lower. Collapsing certainty and impact into one
number hid both, so XGlass ranks by `score × log₁₀(followers)` while displaying
the tier, and never shows a blended number.

**These weights are hand-tuned.** They were set by inspecting real scans and
adjusting until the ranking matched human judgement. That is fitting, not
learning, and it has not been validated across many different accounts. They
are a defensible ranking, not a calibrated probability.

---

![Distance by picture type](images/by-picture-type.png)

## 5. Clusters

Scored individually, a coordinated network of accounts sharing one display name
and one stolen picture reads as a set of unrelated fan accounts — each scoring
low, none remarkable.

In one scan, five accounts shared a display name and the reference picture, with
a combined reach in the hundreds of thousands and three of them funnelling to
chat apps or a lookalike domain. Every one scored as harmless alone.

So XGlass groups candidates by a normalised display name and flags any group of
three or more. Normalisation strips emoji and leading articles, because "The
Silver Fox" and "Silver Fox" are one squat, not two. Word boundaries matter in
that stripping — without them, removing the article "a" turns "black" into
"bl ck" and the group splits anyway. That bug was real.

---

## 6. Discovery

The original design assumed impersonators must appear near their target — in
replies, mentions and quote-tweets, so the target's own audience was the
correct search space.

A measurement appeared to destroy that assumption: of 14 confirmed matches, 12
never appeared in a seven-day sweep of replies and mentions.

**That reasoning was circular, and it is left here as a correction rather than
deleted.** Those 14 were found *by name-space enumeration*, then tested for
presence in replies. The sample was selected for the property being measured, so
the result was guaranteed and says nothing about whether impersonators appear in
timelines generally. Celebrity giveaway reply-spam is a large, documented
population that does exactly that.

What survives: name-space enumeration reaches a real population, and the
research supports it — Nguyen et al. (USENIX Security 2025) found 91% of
impersonator handles in payment-reroute attacks were edit-distance 1 from the
victim's. What does not survive is the claim that proximity is worthless. It
reaches a different population, and dropping it was a mistake.

See [FINDINGS.md](FINDINGS.md) section 4.

Discovery is therefore enumeration, ordered so a truncated scan still finds the
worst offenders first:

1. Handles supplied by the caller — observed, not guessed
2. Bare identity words from the display name
3. Single homoglyph substitutions (`0`↔`o`, `1`↔`l`↔`i`, `5`↔`s`, …)
4. Separator insertions at each interior position
5. Stems with affixes
6. Homoglyph substitutions *combined with* separator insertion
7. Identity words with affixes
8. Numbered variants of each stem
9. Two-character homoglyph substitutions

![Discovery recall against scan depth](images/discovery-recall.png)

Ordering matters more than completeness. At the default depth of 250 candidates
the enumeration reaches 80% of known impersonation patterns, and 90% by 500. The
remaining one uses a random suffix with no relationship to the handle and is not
reachable by any enumeration.

Two details that came directly from real misses:

**Stems matter.** Real impersonator handles were built on the reference handle
with its *last character dropped*, not on the whole handle. Enumerating only
the full handle missed them.

**Case does not matter.** X handles are case-insensitive, so generating both
`...O_7` and `...o_7` doubles the search space for spellings that resolve to
the same account. Everything is generated lowercase.

Against a set of known real impersonators, this enumeration reached **5 of 6
within 357 candidates**. The sixth used a random suffix with no relationship to
the original handle, and is not reachable by any enumeration, which is why
`extra_candidates` exists, for feeding in handles found some other way.
