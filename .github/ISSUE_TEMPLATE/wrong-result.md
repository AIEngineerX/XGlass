---
name: Wrong result
about: XGlass flagged something it shouldn't have, or missed something it should have found
title: "[wrong result] "
labels: accuracy
---

<!--
Please do not name real accounts.

This repository must not become a searchable list of accounts accused of
impersonation. Use `realuser07` and `Silver Fox` in place of any real handle or
display name — see CODE_OF_CONDUCT.md.

Everything below can be described without naming anyone.
-->

### Which way was it wrong?

- [ ] **False positive** — flagged an account that is not impersonating
- [ ] **False negative** — missed an account that is
- [ ] **Wrong tier** — found it, but ranked it too high or too low

### What the pictures look like

Reference picture: <!-- photograph / logo / illustration / NFT collection / default egg -->
Candidate picture: <!-- the same, plus how it differs: cropped, recoloured, mirrored, edited -->

If it was a false negative and the pictures are the same image, roughly how was
it changed? A crop percentage or "cropped toward one corner" is enough.

### What XGlass reported

Run with `--json out.json` and paste the relevant entry, with handles replaced.
The `distance`, `score` and `evidence` fields are the useful part:

```json

```

### What you expected instead

<!-- e.g. "should have been Suspicious, not Impersonation, because ..." -->

### Environment

- XGlass version: <!-- python -m xglass --version -->
- Python:
- OS:

<!--
Known limits before you file — these are documented, not bugs:

  * A different photograph of the same person is not found. XGlass matches one
    picture, not a face.
  * An impersonator on an unrelated handle is not found by a handle search.
    That is the largest known gap.
  * Heavy or off-centre cropping defeats matching.
  * The margin between a real copy and an unrelated picture is 6 bits of 256.

See README.md and docs/METHODOLOGY.md.
-->
