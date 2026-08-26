# Changelog

## 0.1.0 — unreleased

First public version.

### Added
- Perceptual-hash detection of profile-picture reuse: 256-bit DCT hash against a
  14-fingerprint crop- and mirror-augmented reference set.
- Name-space discovery: homoglyphs, multi-character confusables, separator
  insertion and removal, stems, affixes, tail substitution, region and product
  tails, numbered variants, and edit-distance-1 typos.
- Identity-template scoring with tiers, separate confidence and reach, and
  plain-English evidence on every signal.
- Cluster detection across candidates, with Unicode confusable folding.
- Web interface with drag-and-drop reference picture and live progress; CLI;
  JSON export.
- `tests/calibrate.py`, a harness for re-measuring the threshold against any
  avatar population.

### Known limitations
- Off-centre crops defeat matching. Corner-anchored reference fingerprints were
  implemented and measured: they cover a crop at exactly the level
  fingerprinted and miss one two points away. Open.
- The margin between real copies and unrelated pictures is 6 bits of 256.
- Scoring weights are hand-tuned against a small number of real scans, not
  learned from labelled data.
- Discovery cannot reach an impersonator using an unrelated handle, which is a
  common shape. `extra_candidates` is the escape hatch.
- No authentication, CSRF protection or per-IP rate limiting. Localhost only.

### Corrections made during development
- The documented 26-bit match margin was wrong; it came from one scan's
  candidate pool rather than a representative sample. Measured properly across
  70 real avatars the closest unrelated pair is 76, so the threshold moved from
  78 to 70 and the real margin is 6 bits.
- Handle validation used `$`, which in Python also matches before a trailing
  newline. Anchored with `\Z`.
- The host allowlist checked hostname but not port or path.
- Six scoring signals matched substrings where tokens or hosts were meant.
