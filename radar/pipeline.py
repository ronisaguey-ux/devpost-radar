"""Orchestration: list the open online hackathons, then judge each one.

The Devpost listing API only returns 9 events per page and caps its
``prize_amount`` at whatever is in the header widget, so the pipeline always
pages the listing, then reads each event's own page and its rules page.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import dom
from .classify import Eligibility, Profile, Verdict, assess
from .fetcher import Fetcher

LISTING = (
    "https://devpost.com/api/hackathons"
    "?status%5B%5D=open&challenge_type%5B%5D=online&sort_by=recently-added&page={page}"
)
MAX_PAGES = 6


@dataclass
class Event:
    slug: str
    title: str
    url: str
    dates: str
    headline_prize: float
    eligibility: Eligibility | None = None
    verdict: Verdict = Verdict.UNKNOWN
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        e = self.eligibility or Eligibility()
        return {
            "slug": self.slug,
            "title": self.title,
            "url": self.url,
            "dates": self.dates,
            "headline_prize": self.headline_prize,
            "cash": e.cash,
            "cash_max": e.cash_max,
            "non_cash_only": e.non_cash_only,
            "age": e.age_label,
            "requires_majority": e.requires_majority,
            "enrolment_required": e.enrolment_required,
            "region_limited": e.region_limited,
            "panel": e.panel,
            "verdict": self.verdict.value,
            "reasons": self.reasons,
            "evidence": e.evidence,
        }


def slug_of(url: str) -> str:
    m = re.search(r"//([a-z0-9-]+)\.devpost\.com", url or "")
    return m.group(1) if m else (url or "?")


def list_open(fetcher: Fetcher) -> list[dict]:
    """Page the Devpost listing until it stops yielding new slugs."""
    seen: dict[str, dict] = {}
    for page in range(1, MAX_PAGES + 1):
        try:
            payload = fetcher.get_json(LISTING.format(page=page))
        except Exception:
            break
        batch = payload.get("hackathons") or []
        if not batch:
            break
        before = len(seen)
        for h in batch:
            seen.setdefault(slug_of(h.get("url", "")), h)
        if len(seen) == before:  # the API loops the final page; stop
            break
    return list(seen.values())


def parse_headline_prize(prize_html: str) -> float:
    """Pull the numeric value out of the listing widget's prize markup."""
    if not prize_html:
        return 0.0
    vals = dom.money_amounts(dom.strip_tags(prize_html))
    return vals[0] if vals else 0.0


def build_event(hack: dict) -> Event:
    url = (hack.get("url") or "").rstrip("/")
    return Event(
        slug=slug_of(url),
        title=hack.get("title") or slug_of(url),
        url=url,
        dates=hack.get("submission_period_dates") or "",
        headline_prize=parse_headline_prize(hack.get("prize_amount") or ""),
    )


def analyse(fetcher: Fetcher, event: Event, profile: Profile) -> Event:
    """Fetch the event page + rules page, then classify against `profile`."""
    try:
        page_html = fetcher.get(event.url + "/")
    except Exception:
        page_html = ""
    try:
        rules_text = dom.to_text(fetcher.get(event.url + "/rules"))
    except Exception:
        rules_text = ""

    panel = dom.list_items(page_html, "eligibility-list")
    e, verdict, reasons = assess(
        profile=profile,
        panel_items=panel,
        rules_text=rules_text,
        prize_amount=event.headline_prize,
        prize_text=dom.to_text(page_html),
    )
    event.eligibility = e
    event.verdict = verdict
    event.reasons = reasons
    return event


_ORDER = {
    Verdict.ELIGIBLE: 0,
    Verdict.UNKNOWN: 1,
    Verdict.BLOCKED_MONEY: 2,
    Verdict.BLOCKED_ENROLMENT: 3,
    Verdict.BLOCKED_AGE: 4,
    Verdict.BLOCKED_REGION: 5,
}


def scan(
    profile: Profile,
    *,
    fetcher: Fetcher | None = None,
    limit: int | None = None,
) -> list[Event]:
    """Full scan: list, fetch, classify. Returns events sorted best-first."""
    fetcher = fetcher or Fetcher()
    events = [build_event(h) for h in list_open(fetcher)]
    if limit:
        events = events[:limit]
    events = [analyse(fetcher, ev, profile) for ev in events]
    events.sort(key=lambda x: (_ORDER.get(x.verdict, 9), -x.headline_prize))
    return events
