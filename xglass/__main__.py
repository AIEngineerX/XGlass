"""Command line entry point.

    python -m xglass realuser07              scan an account
    python -m xglass realuser07 --json out.json
    python -m xglass serve                  start the web interface
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .scan import DEFAULT_LIMIT, scan
from .sources import SourceError, decode_image


def _print(result) -> None:
    ref = result.reference
    print(f"\n  XGlass {__version__} — @{ref.handle} ({ref.name})")
    print(f"  checked {result.existing:,} real accounts of {result.checked:,} name variations "
          f"in {result.duration:.0f}s\n")

    if not result.matches:
        print("  No accounts are using this picture.\n")
        return

    for v in result.matches:
        print(f"  [{v.tier_label.upper()}] @{v.profile.handle}  "
              f"{v.reach:,} followers  ·  {v.match_note}")
        print(f"      {v.profile.name}")
        for signal in v.signals:
            print(f"        - {signal.text}")
        print()

    counts = result.by_tier()
    print(f"  {len(result.matches)} using the picture · "
          f"{counts['IMPERSONATION']} impersonation · {counts['LIKELY']} likely fake · "
          f"reaching {result.total_reach:,} people\n")
    for cluster in result.clusters:
        members = ", ".join("@" + m.profile.handle for m in cluster["members"])
        print(f"  Cluster “{cluster['name']}” ({len(cluster['members'])} accounts, "
              f"{cluster['reach']:,} followers): {members}\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="xglass", description="Find X accounts using someone else's profile picture.")
    parser.add_argument("target", help="X handle to protect, or 'serve' to start the web interface")
    parser.add_argument("--image", type=Path, help="search for this picture instead of the account's current one")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="name variations to check")
    parser.add_argument("--json", type=Path, help="write full results, including scoring weights, here")
    parser.add_argument("--host", default="127.0.0.1", help="serve: bind address")
    parser.add_argument("--port", type=int, default=8000, help="serve: port")
    parser.add_argument("--version", action="version", version=f"xglass {__version__}")
    args = parser.parse_args(argv)

    if args.target == "serve":
        from .server import serve
        print(f"  XGlass on http://{args.host}:{args.port}")
        serve(host=args.host, port=args.port)
        return 0

    image = None
    if args.image:
        try:
            image = decode_image(args.image.read_bytes())
        except (OSError, SourceError) as exc:
            print(f"  Could not read {args.image}: {exc}", file=sys.stderr)
            return 2

    last = {"n": 0}

    def progress(done: int, total: int, _current: str) -> None:
        if done - last["n"] >= 10 or done == total:
            last["n"] = done
            print(f"\r  checking… {done}/{total}", end="", flush=True)

    try:
        result = scan(args.target, reference_image=image, limit=args.limit, progress=progress)
    except SourceError as exc:
        print(f"\n  {exc}", file=sys.stderr)
        return 1
    print("\r" + " " * 40, end="\r")

    _print(result)

    if args.json:
        from .server import _serialise
        args.json.write_text(json.dumps(_serialise(result), indent=2), encoding="utf-8")
        print(f"  Wrote {args.json}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
