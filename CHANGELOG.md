# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Nothing yet.

## [0.1.0] — unreleased

First public version. Alpha on purpose: the match margin is 6 bits of 256, the
scoring weights are fitted to a small number of real scans, and the commonest
impersonation shape on X is out of reach of the discovery method. All three are
documented rather than hidden.

### Added

- **Picture matching.** 256-bit DCT perceptual hash against a 14-fingerprint
  crop- and mirror-augmented reference set. Catches re-encoding, rescaling,
  recolouring, mirroring and light cropping, including a copy six bytes
  different from the original that a file hash misses.
- **Discovery by name-space enumeration.** Homoglyphs, multi-character
  confusables (`rn`/`m`, `vv`/`w`), separator insertion and removal, stems,
  affixes, tail substitution, region and product tails, numbered variants, and
  edit-distance-1 typos. Ordered so a truncated scan still finds the obvious
  impersonations first.
- **Identity-template scoring.** Twenty signals across what an account copied
  (picture, bio, display name, handle shape, link) and what it added (lookalike
  domains, off-platform funnels, "support" naming, painted verification ticks,
  bio lures, a paid blue tick beside a stolen face). Tiers rather than a
  weighted average; confidence and reach reported separately.
- **Handle history.** Rename dates from the profile API, and previously used
  handles from a public archive for accounts that already matched. An account
  wearing a stolen face under a handle it took last month is the takeover
  pattern with the receipt attached.
- **Cluster detection** across candidates, with Unicode confusable folding, so a
  coordinated network stops reading as a set of unrelated fan accounts.
- **Interfaces.** Web interface with drag-and-drop reference picture and live
  progress; command line; JSON export carrying the numeric weights the interface
  deliberately hides.
- **Harnesses.** `tests.benchmark` regenerates every figure and number in the
  documentation from real avatars; `tests.calibrate` re-measures the threshold
  against any population; `tests.adversarial` throws hostile input at every
  layer; `tests.demo` renders the interface with invented data for screenshots.
- Docker image and compose file, published to loopback by default.

### Security

- Handles validated against X's grammar before reaching a URL, anchored with
  `\Z` because Python's `$` also matches before a trailing newline.
- Three-host allowlist re-checked on every redirect hop, with ports pinned to
  443 and paths pinned per host.
- Download size, response size and decoded pixel caps, shared by uploads and
  fetches so an uploaded file gets no more trust than a fetched one.
- Deliberately absent: bulk mode, reporting automation, stored scan history,
  follower-graph collection. Their absence is a feature.

### Fixed during development

Kept visible because each was found by measurement rather than review, and the
corrections are the reason to trust the remaining numbers.

- The documented 26-bit match margin was wrong. It came from one scan's
  candidate pool rather than a representative sample. Measured across 70 real
  avatars the closest unrelated pair is 76, so the threshold moved from 78 to 70
  and the real margin is 6 bits.
- Transform robustness was measured on synthetic fixtures, which flattered it. A
  20% crop is detected on four pictures in five, not all of them.
- The commonest impersonation shape, a copied picture and display name on an
  unrelated handle, scored 35 against a 45 threshold and was filed under "uses
  the picture".
- `verified` was displayed as a trust badge. On X it is a paid product that
  impersonators buy precisely to pass that glance.
- An old join date was read as innocence. It is the birthday of the account id
  and does not move when a handle is sold.
- Six scoring signals matched substrings where tokens or hosts were meant.
- Stylised display names produced no identity words at all, so discovery
  generated nothing for them.
- `reference_set()` crashed on a 1×1 picture.

### Known limitations

- The most common fake on X today copies the display name and buys a blue tick
  while using an unrelated handle. No handle permutation generates that. This is
  the largest recall gap.
- Heavy and off-centre cropping defeats matching. Corner-anchored reference
  fingerprints were implemented and measured: they cover a crop at exactly the
  level fingerprinted and miss one two points away.
- A different photograph of the same person is not found. That needs face
  embeddings.
- The margin between real copies and unrelated pictures is 6 bits of 256.
- Scoring weights are hand-tuned, not learned from labelled data.
- No authentication, CSRF protection or per-IP rate limiting. Localhost only.

[Unreleased]: https://github.com/AIEngineerX/XGlass/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/AIEngineerX/XGlass/releases/tag/v0.1.0
