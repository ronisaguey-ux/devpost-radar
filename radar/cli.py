"""Command line entry point.

    python -m radar --age 16                      # what can a 16 year old enter?
    python -m radar --age 16 --json out.json      # machine-readable
    python -m radar --age 16 --offline            # re-run against the cache
"""
from __future__ import annotations

import argparse
import json
import sys

from .classify import Profile, Verdict
from .fetcher import Fetcher
from .pipeline import scan

ICON = {
    Verdict.ELIGIBLE: "PASS",
    Verdict.UNKNOWN: "????",
    Verdict.BLOCKED_AGE: "AGE ",
    Verdict.BLOCKED_ENROLMENT: "STU ",
    Verdict.BLOCKED_MONEY: "CASH",
    Verdict.BLOCKED_REGION: "REG ",
}


def render(events, *, show_blocked: bool = False, stream=sys.stdout) -> None:
    shown = 0
    for ev in events:
        v = ev.verdict
        if not show_blocked and v is not Verdict.ELIGIBLE:
            continue
        e = ev.eligibility
        cash = f"${e.cash_max:,.0f}" if (e and e.cash and e.cash_max) else "—"
        print(
            f"[{ICON.get(v, '??  ')}] {ev.title[:52]:52} "
            f"{('cash ' + cash):>12}  age {e.age_label if e else '?':>16}  "
            f"{'enrolled-only' if (e and e.enrolment_required) else ''}",
            file=stream,
        )
        for r in ev.reasons:
            print(f"         · {r}", file=stream)
        shown += 1
    if not shown:
        print("No events matched.", file=stream)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="radar", description="Which open hackathons can a given person win cash in?"
    )
    ap.add_argument("--age", type=int, required=True, help="entrant's age")
    ap.add_argument(
        "--enrolled",
        action="store_true",
        help="set if the entrant is an enrolled student",
    )
    ap.add_argument("--country", default="US")
    ap.add_argument(
        "--no-cash",
        action="store_true",
        help="accept non-cash prizes too",
    )
    ap.add_argument("--json", metavar="PATH", help="write full results as JSON")
    ap.add_argument("--all", action="store_true", help="show blocked events too")
    ap.add_argument("--offline", action="store_true", help="use the cache only")
    ap.add_argument("--limit", type=int, default=None, help="only scan N events")
    args = ap.parse_args(argv)

    profile = Profile(
        age=args.age,
        enrolled=args.enrolled,
        country=args.country.upper(),
        wants_cash=not args.no_cash,
    )
    fetcher = Fetcher(offline=args.offline)
    events = scan(profile, fetcher=fetcher, limit=args.limit)

    eligible = [e for e in events if e.verdict is Verdict.ELIGIBLE]
    print(
        f"Scanned {len(events)} open online hackathons for a "
        f"{profile.age} year old"
        f"{' (enrolled)' if profile.enrolled else ''}. "
        f"{len(eligible)} pass.\n"
    )
    render(events, show_blocked=args.all)
    print(f"\n({fetcher.stats['cache_hits']} cache hits, "
          f"{fetcher.stats['network']} network fetches)", file=sys.stderr)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump([e.to_dict() for e in events], fh, indent=2)
        print(f"wrote {args.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
