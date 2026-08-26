# Contributing

## Before anything else

Read [docs/RESPONSIBLE-USE.md](docs/RESPONSIBLE-USE.md). Some contributions
will be declined regardless of quality because they turn a defensive tool into
an offensive one — bulk scanning, automated reporting, stored dossiers,
follower-graph harvesting. The absence of those is a feature.

## Getting set up

```bash
git clone https://github.com/AIEngineerX/XGlass
cd XGlass
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest tests -v
python -m xglass serve
```

Python 3.10 or newer.

## The one test that matters

`tests/test_separation.py` asserts the property the whole tool rests on: every
transformed copy of a picture lands nearer than every unrelated picture, with
the match threshold cleanly between them.

If you change anything in `hashing.py` (the hash width, the DCT block, the crop
levels, the reference set) run it and read the numbers, not just the pass/fail.
The real margin is 6 bits of 256. A change that keeps the test green while
halving that has broken the tool without breaking the test.

Better still, run `python -m tests.benchmark`. It measures against real avatars
rather than synthetic fixtures, and regenerates the figures in the docs.

The crop-augmentation test exists specifically to stop someone deleting the
augmented reference set as redundant computation. It looks redundant. It is
the reason this works.

## Standards

**No mocks.** Tests run against real code. Image fixtures are synthesised at
test time rather than committed, so the repository never contains a real
person's photograph. Keep it that way.

**No real handles in the repository.** Not in code, comments, tests, docs or
commit messages. Use `realuser07` and `Silver Fox` — they carry the shape that
makes examples meaningful (trailing digits, a two-word display name) without
naming anyone. A public repository full of accounts accused of impersonation is
a harassment vector and a defamation risk.

**Never commit scan output.** `out/` is ignored. Scan results contain real
people's handles, pictures and bios.

**Keep the host allowlist.** Any new network code goes through `sources._get`
or re-implements the same per-hop host check. It is the main control between a
user-supplied string and a request to an internal address.

**Say what you measured.** Claims about accuracy belong in
[docs/METHODOLOGY.md](docs/METHODOLOGY.md) with the numbers that produced them.
If you tuned a weight, say what you tuned it against and how many samples.

**Write for the person reading the result.** Every `Signal` carries a sentence
a non-technical person can act on. Bit distances, weights and scores stay out
of the interface — they belong in the JSON export. "Bio copied word-for-word"
is useful; "distance 48/256, +40" is not.

## Where help is genuinely needed

**Closing the heavy-crop gap.** A 20% crop is detected on four pictures in five,
and an off-centre crop misses entirely. Corner-anchored reference fingerprints
were tried and measured: they cover a crop at exactly the level fingerprinted
and miss one two points away. Closing this properly needs a translation-tolerant
descriptor, not more fingerprints. It is the largest open gap.

**Threshold calibration for generated collections.** Members of a single NFT
collection are far more alike than anything in the current sample and remain
unmeasured. Broad flat artwork measured no worse than photographs (80 against
78), so the concern is narrower than it first appeared, but it is untested.

**Validating the scoring weights.** They are hand-tuned against a small number
of real scans. Labelled data across many different accounts would let them be
fitted properly, or replaced.

**Face embeddings**, as an optional extra signal, to catch a *different
photograph* of the same person, which perceptual hashing structurally cannot.
It must stay optional and clearly labelled: face matching carries privacy
implications that picture matching does not.

**Additional data sources.** See the interface in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). A paid provider adapter would let
people run at volume without leaning on a free community service.

## Pull requests

One change per PR. Say what you measured. If you touched matching or scoring,
include before-and-after numbers.

By contributing you agree your work is licensed under the MIT licence in
[LICENSE](LICENSE).
