# Architecture

Six modules, each with one job, plain data between them. Nothing imports the
web layer except the web layer.

```
                       handle  (+ optional picture)
                              │
                    ┌─────────▼─────────┐
                    │     sources       │  the only code that touches the network
                    │  fetch_profile    │  handle validation · host allowlist
                    │  fetch_image      │  size + pixel caps
                    └─────────┬─────────┘
                              │ Profile, PIL.Image
              ┌───────────────┼───────────────┐
              │                               │
   ┌──────────▼─────────┐        ┌────────────▼───────────┐
   │      hashing       │        │       discovery        │
   │  reference_set()   │        │    permutations()      │
   │  phash() distance()│        │  homoglyphs · stems    │
   └──────────┬─────────┘        └────────────┬───────────┘
              │ 14 fingerprints               │ candidate handles
              └───────────────┬───────────────┘
                    ┌─────────▼─────────┐
                    │       scan        │  bounded thread pool + rate limiter
                    │     scan()        │  fetch → fingerprint → compare
                    └─────────┬─────────┘
                              │ matches
                    ┌─────────▼─────────┐
                    │      scoring      │  signals · tiers · clusters
                    │  score()          │
                    │  apply_clusters() │
                    └─────────┬─────────┘
                              │ Verdict[]
              ┌───────────────┴───────────────┐
     ┌────────▼────────┐            ┌─────────▼────────┐
     │    __main__     │            │      server      │
     │   terminal      │            │  FastAPI + Jinja │
     └─────────────────┘            └──────────────────┘
```

## Modules

**`sources.py`** — the security boundary. The only module that opens a socket.
Validates handles against X's grammar before they reach a URL, enforces a
two-host allowlist on every redirect hop, and caps download size and decoded
pixels. Returns a `Profile` dataclass. See [SECURITY.md](../SECURITY.md).

**`hashing.py`** — pure functions over images, no I/O. `phash()` produces a
256-bit fingerprint; `reference_set()` produces the fourteen crop- and
mirror-augmented fingerprints of the reference; `distance()` returns the
closest match across that set. Also holds `describe()`, which turns a bit
distance into a sentence a person can read — the interface never shows the
number.

**`discovery.py`** — pure string generation, no I/O and no knowledge of
scoring. Produces candidate handles ordered most-likely-first, so a scan capped
at 100 still finds the obvious impersonations.

**`scoring.py`** — turns a matched profile into a `Verdict`: a list of
`Signal`s, a tier, and separate confidence and reach. Every `Signal` carries
both the sentence a person reads and the numeric weight, which stays out of the
interface and appears only in the JSON export. `apply_clusters()` is the one
function that looks across candidates rather than at one.

**`scan.py`** — orchestration. Fingerprinting is effectively free; fetching is
not, so the thread pool and the process-wide token-bucket rate limiter both
live here. Reports progress through a callback so the web layer can show it.

**`server.py`** — FastAPI. A scan takes about a minute, so it runs as a
background job the browser polls rather than a request that hangs. Jobs live in
memory with a TTL and a hard cap.

**`__main__.py`** — terminal entry point, and `serve` for the web interface.

## Data flow

`Profile` and `Verdict` are plain dataclasses. Nothing downstream of `sources`
knows where the data came from, which is what makes swapping in a paid X data
provider a matter of writing one function.

## Adding a data source

Implement two functions with these signatures and point `scan.py` at them:

```python
def fetch_profile(handle: str, session=None) -> Optional[Profile]: ...
def fetch_image(url: str, session=None) -> PIL.Image.Image: ...
```

`fetch_profile` must return `None` for "no such account" and raise
`SourceError` for anything else. That distinction matters: a scanner that
treats a rate-limit response as "account doesn't exist" silently under-reports,
which is the worst failure mode a detection tool can have.

Whatever you add, keep the host allowlist. It is the main thing standing
between a user-supplied string and a request to an internal address.

## Testing

`tests/` runs against real code and generated fixtures — no mocks. The
fixtures are synthesised at test time rather than committed, so the repository
contains no real person's photograph.

The most important test asserts the separation property directly: every
transformed copy must land nearer than every unrelated image, with the
threshold between them. If a refactor breaks that, the tool is broken however
well it runs.
