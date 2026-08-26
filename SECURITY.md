# Security

## Reporting a vulnerability

Open a [private security advisory](https://github.com/AIEngineerX/XGlass/security/advisories/new)
rather than a public issue. You should get a first response within a few days.

Please include what an attacker gains, the smallest input that reproduces it,
and the version or commit you tested. Do not include working exploit code for
anything that reaches a third-party service.

## Threat model

Every network request XGlass makes begins with something a user typed. That is
the whole of the attack surface, and it drives every control below.

### Handled

**Server-side request forgery.** A handle is interpolated into a URL, so it is
validated against X's own grammar (`\A[A-Za-z0-9_]{1,15}\Z` — `\Z`, not `$`, because Python's `$` also matches before a trailing newline) before it can reach
one. Separately, only two hosts may ever be contacted — `api.fxtwitter.com` and
`pbs.twimg.com`, and that allowlist is re-checked **on every redirect hop**
rather than trusted once, so an upstream redirect cannot walk the fetcher onto
an internal address. Port is pinned to 443, and every host except the profile
API is pinned to specific path prefixes, so a manipulated URL cannot reach an
arbitrary port or object. Redirects are capped at three.

| Host | For | Path pin |
|---|---|---|
| `api.fxtwitter.com` | public profile data | none |
| `pbs.twimg.com` | pictures | `/profile_images/`, `/profile_banners/`, `/media/` |
| `api.memory.lol` | observed handle history | `/v1/tw/` |

`api.memory.lol` is a public archive of X handle history. It is queried **only
for accounts that already matched**, never for the candidate list, so it sees a
handful of account ids per scan rather than every handle guessed. Its failures
are swallowed rather than raised: history is an enrichment and must not fail a
scan. If you would rather not contact it at all, remove it from `ALLOWED` and
`handle_history` returns empty.

**Decompression bombs.** `Pillow`'s global pixel ceiling is lowered to 40
megapixels, well below its default. Downloads are streamed and abandoned past
8 MB, and the declared `Content-Length` is checked before the body is read.
Uploads pass through the same decoder as downloads, so an uploaded file gets no
more trust than a fetched one.

**Malformed images.** `Image.verify()` runs before decoding, and any failure
raises rather than returning a partial image.

**Untrusted upstream responses.** The profile API is a third party, not a
trusted peer. Response bodies are capped at 512 KB before parsing, the body's
own status code is honoured, and a suspended account raises rather than being
reported as missing, a suspended impersonator returned as "not found" would
read as clean.

**Cross-site scripting.** Bios, display names and links are attacker-controlled
text rendered into HTML. Jinja2 autoescaping is on and no template uses `|safe`
on remote content.

**Memory exhaustion via the job store.** Scans are held in memory, capped at 64
concurrent jobs with a 30-minute TTL, oldest evicted first.

### Not handled — read before deploying publicly

**There is no authentication and no per-IP rate limiting.** There is a
process-wide cap of two concurrent scans and a self-imposed upstream rate
limit, but neither is per-user. The default bind is `127.0.0.1` deliberately. Exposed to the internet as-is, anyone can queue
scans that make hundreds of upstream requests each, using your IP and your
goodwill with a free community API.

If you deploy this publicly you must add, at minimum: authentication or a proof
of work, per-IP rate limiting, and CSRF protection on `POST /api/scan` — there
is none, so a cross-site form can start scans on a user's behalf. Consider swapping
`api.fxtwitter.com` for a paid provider with your own key so the cost of abuse
lands on you rather than on a volunteer service.

**Job IDs are unguessable but not access-controlled.** Anyone holding a scan's
ID can read its results for 30 minutes. IDs are 64 bits of `uuid4`, so they
will not be guessed, but they will be leaked by a `Referer` header if a results
page links out. Treat a scan URL as a bearer token.

**Uploaded pictures are held in memory for the life of the scan** and never
written to disk, but they are not encrypted and will appear in a core dump.

**Outbound requests are not proxied.** Your IP is visible to `fxtwitter` and to
X's CDN. If that matters for your threat model, route through a proxy.

## Deliberate non-features

Some things are absent because adding them would make this a harassment tool,
not a defensive one:

- **No bulk or batch mode.** One target per scan, on purpose.
- **No reporting automation.** XGlass will not file a report, send a message,
  or contact an account on your behalf. Findings need a human.
- **No stored scan history or cross-scan index.** Nothing accumulates into a
  dossier on anybody.
- **No DM, follower-graph or engagement collection.** Public profile fields
  only, and only for accounts the enumeration surfaces.

See [docs/RESPONSIBLE-USE.md](docs/RESPONSIBLE-USE.md).

## Dependencies

Runtime dependencies are pinned by minimum version in `requirements.txt` and
kept few on purpose. `Pillow` handles untrusted image data and is the component
most worth keeping current — subscribe to its advisories if you deploy this.
