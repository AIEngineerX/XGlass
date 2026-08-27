### What this changes

### What you measured

<!--
Required if you touched matching or scoring. Numbers before and after.

  python -m pytest tests -q
  python -m tests.benchmark      # regenerates the figures and the numbers
  python -m tests.adversarial    # hostile input sweep

A change that keeps the tests green while narrowing the 6-bit margin has broken
the tool without breaking the test. Read the numbers, not just pass/fail.
-->

### Checklist

- [ ] Tests pass, and any behaviour change has a test
- [ ] No real handles in code, tests, docs or commit messages
- [ ] No scan output committed (`out/` is ignored for a reason)
- [ ] Any new network call goes through `sources._get` and the host allowlist
- [ ] Claims about accuracy are in `docs/METHODOLOGY.md` with the numbers behind them
