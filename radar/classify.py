"""The classification engine: can a specific person enter, and is the money real?

Two rules drive everything here, both learned the hard way by reading these
pages directly:

1.  The Devpost *eligibility panel* and the hackathon's *rules page* disagree.
    The panel is a summary widget and can carry a stale default (Next Byte Hacks
    V5's panel still said "students only" after the rules were relaxed to
    "13 years or older").  When they conflict, the rules page wins.

2.  A headline prize figure is not money.  Devpost happily renders
    "$14,644 in prizes" for an event whose own rules say winners "will not
    receive cash, only the award; this is just the cash value of the prize".
    Cash is only real when the prize copy says so.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from .dom import money_amounts as dom_money


class Verdict(str, Enum):
    ELIGIBLE = "eligible"
    BLOCKED_AGE = "blocked: age"
    BLOCKED_ENROLMENT = "blocked: enrolled students only"
    BLOCKED_MONEY = "blocked: no cash"
    BLOCKED_REGION = "blocked: region"
    UNKNOWN = "unknown"


# --- age -------------------------------------------------------------------
_MAJORITY = re.compile(
    r"(age of majority|legal age of majority|"
    r"(?:at least|older than|over)\s+(?:the age of\s+)?18\b|"
    r"18\s*(?:years old|years of age|years or older|\+)|"
    r"must be\s+18\b|"
    r"aged?\s+18\b|"
    r"under\s+the\s+age\s+of\s+18)",
    re.I,
)
_MIN_AGE = re.compile(
    r"(?:ages?|aged)\s+(\d{1,2})\s*(?:\+|and up|or older|or above)", re.I
)
_MIN_AGE2 = re.compile(r"(\d{1,2})\s*years?\s+(?:of age\s+)?or\s+older", re.I)
_AT_LEAST = re.compile(r"(?:at least|minimum age of|minimum of)\s+(\d{1,2})", re.I)
_RANGE = re.compile(
    r"(?:ages?|aged)\s+(\d{1,2})\s*(?:to|through|-|–|—)\s*(\d{1,2})", re.I
)
_ALL_AGES = re.compile(
    r"(all ages|any age|no age (?:limit|restriction)|"
    r"of all ages|open to everyone regardless of age|without age limit)",
    re.I,
)

# --- enrolment -------------------------------------------------------------
_ENROLMENT = re.compile(
    r"(students?\s+only|only\s+students|"
    r"must be (?:a |an |currently )?(?:enrolled|a student)|"
    r"(?:currently|actively)\s+enrolled|"
    r"enrolled (?:in|at|as)\b|"
    r"high[\s-]school students?|"
    r"(?:college|university|undergraduate|graduate)\s+students?\b|"
    r"proof of enrollment|"
    r"school-issued (?:email|address)|"
    r"\.edu\b|"
    r"educational institution|"
    r"member of (?:a |an )?(?:school|university|college)|"
    r"students? of [A-Z][A-Za-z]+ (?:University|College))",
    re.I,
)
# Phrases that look like enrolment but are scoping, not requiring it.
_ENROLMENT_ESCAPE = re.compile(
    r"(students?\s+(?:are\s+)?welcome|open to students and|"
    r"whether you are an? \w+ student|including students)",
    re.I,
)

# --- cash vs credits -------------------------------------------------------
_ONLY_AWARD = re.compile(
    r"(will not receive cash|no cash(?: prize)?|"
    r"only the award|not a cash prize|this is not a cash|"
    r"non[- ]cash (?:prize|award|only)|"
    r"\d+\s+non[- ]cash prizes?|"
    r"cash value of the prize|"
    r"prizes? (?:are|is) (?:in the form of|awarded in) (?:credits|licen[cs]es))",
    re.I,
)
# A cash match must not be the tail of a negation.  "non-cash prizes" contains
# the substring "cash prize", and "no cash" contains "cash" — without the
# lookbehinds this regex cheerfully certifies a credits-only event as cash.
_CASH = re.compile(
    r"(?<!non-)(?<!no\s)(?<!not\s)(?<!not a\s)"
    r"(?:\$\s?[\d,]+\s*(?:in\s+)?cash"
    r"|cash prize"
    r"|\$\s?[\d,]+[^.\n]{0,40}\bin cash\b"
    r"|\bin cash\b)",
    re.I,
)

_REGION_ONLY = re.compile(
    r"(only specific countries|open to (?:residents|participants) of [A-Z][A-Za-z ]+|"
    r"[A-Z][a-z]+ only\b|(?:US|USA|United States) only)",
)

# A rules page that says "open to participants worldwide" has *affirmatively*
# declined to require enrolment.  Without this signal a stale "students only"
# panel tag would override a clearly open rules page — which is exactly the
# Next Byte Hacks V5 case this tool exists to catch.
_RULES_OPEN = re.compile(
    r"(open to (?:participants|everyone|anyone|all|individuals|builders|"
    r"developers|creators|teams)\b"
    r"|open to the (?:public|world)"
    r"|anyone can (?:join|participate|enter)"
    r"|no (?:occupational|corporate|age|enrol?ment) restrictions"
    r"|zero .{0,40}restrictions)",
    re.I,
)


@dataclass
class Eligibility:
    """What the event demands of an entrant."""

    requires_majority: bool = False
    age_min: int | None = None
    age_max: int | None = None
    all_ages: bool = False
    enrolment_required: bool = False
    region_limited: bool = False
    cash: bool = False
    non_cash_only: bool = False
    cash_max: float = 0.0
    headline_prize: float = 0.0
    panel: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)

    # -- interpretation -----------------------------------------------------
    def age_ok(self, age: int) -> bool | None:
        if self.requires_majority:
            return age >= 18
        if self.age_min is not None and age < self.age_min:
            return False
        if self.age_max is not None and age > self.age_max:
            return False
        if self.all_ages or self.age_min is not None or self.age_max is not None:
            return True
        return None

    @property
    def age_label(self) -> str:
        if self.requires_majority:
            return "18+ (age of majority)"
        if self.age_min is not None and self.age_max is not None:
            return f"{self.age_min}-{self.age_max}"
        if self.age_min is not None:
            return f"{self.age_min}+"
        if self.age_max is not None:
            return f"up to {self.age_max}"
        if self.all_ages:
            return "all ages"
        return "unstated"


@dataclass
class Profile:
    """The person we are matching events against."""

    age: int
    enrolled: bool = False
    country: str = "US"
    wants_cash: bool = True

    @classmethod
    def from_cli(cls, spec: str) -> "Profile":
        """Parse ``age=16,enrolled=false,country=US``."""
        vals: dict[str, str] = {}
        for part in spec.split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                vals[k.strip().lower()] = v.strip()
        return cls(
            age=int(vals.get("age", 0)),
            enrolled=vals.get("enrolled", "false").lower() in {"1", "true", "yes"},
            country=vals.get("country", "US").upper(),
            wants_cash=vals.get("wants_cash", "true").lower() in {"1", "true", "yes"},
        )


def _first(pattern: re.Pattern, text: str) -> str | None:
    m = pattern.search(text)
    return m.group(0).strip() if m else None


def extract_rules_eligibility(rules_text: str) -> Eligibility:
    """Derive an :class:`Eligibility` from a rules page's flattened text."""
    e = Eligibility()
    t = rules_text

    if hit := _first(_MAJORITY, t):
        e.requires_majority = True
        e.evidence.append(f"rules: majority — {hit!r}")

    for pat, label in ((_MIN_AGE, "min"), (_MIN_AGE2, "min"), (_AT_LEAST, "at_least")):
        m = pat.search(t)
        if m:
            val = int(m.group(1))
            e.age_min = val if e.age_min is None else min(e.age_min, val)
            e.evidence.append(f"rules: min age {val} — {m.group(0).strip()!r}")

    m = _RANGE.search(t)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        if 5 <= lo <= hi <= 100:
            e.age_min = lo if e.age_min is None else min(e.age_min, lo)
            e.age_max = hi
            e.evidence.append(f"rules: age range {lo}-{hi} — {m.group(0).strip()!r}")

    if hit := _first(_ALL_AGES, t):
        e.all_ages = True
        e.evidence.append(f"rules: all ages — {hit!r}")

    enrol = None
    m = _ENROLMENT.search(t)
    if m:
        # make sure it is not an "open to students and everyone else" phrasing
        window = t[max(0, m.start() - 120) : m.end() + 120]
        if not _ENROLMENT_ESCAPE.search(window):
            enrol = m.group(0).strip()
    if enrol:
        e.enrolment_required = True
        e.evidence.append(f"rules: enrolment — {enrol!r}")

    if _ONLY_AWARD.search(t):
        e.non_cash_only = True
        e.evidence.append("rules: non-cash — 'only the award' language present")
    elif _CASH.search(t):
        e.cash = True
        e.evidence.append(f"rules: cash — {_CASH.search(t).group(0).strip()!r}")

    return e


def extract_panel_eligibility(items: list[str]) -> tuple[bool, bool, bool]:
    """Return (requires_majority, enrolment_required, region_limited) from the panel."""
    blob = " | ".join(items)
    majority = bool(re.search(r"age of majority|(?:at least|over)\s+18", blob, re.I))
    enrol = bool(
        re.search(r"students?\s+only|enrolled|college students|high school", blob, re.I)
    )
    region = bool(re.search(r"only|specific countries|residents of", blob, re.I))
    return majority, enrol, region


def assess(
    *,
    profile: Profile,
    panel_items: list[str],
    rules_text: str,
    prize_amount: float = 0.0,
    prize_text: str = "",
) -> tuple[Eligibility, Verdict, list[str]]:
    """Combine the panel, the rules page and the prize copy into one verdict.

    The rules page is authoritative; the panel only fills gaps.
    """
    e = extract_rules_eligibility(rules_text) if rules_text else Eligibility()
    e.panel = list(panel_items)
    e.headline_prize = prize_amount

    p_majority, p_enrol, p_region = extract_panel_eligibility(panel_items)

    # The rules page wins *where it speaks*.  Where it is silent on a dimension,
    # the panel is the only signal we have and it is used — otherwise an event
    # that states its age gate only in the panel would look open to anyone.
    rules_speaks_on_age = bool(
        e.requires_majority or e.age_min is not None or e.age_max is not None or e.all_ages
    )
    rules_speaks_on_enrolment = e.enrolment_required
    rules_available = len(rules_text) > 400
    rules_declares_open = bool(_RULES_OPEN.search(rules_text))

    if not rules_available:
        e.evidence.append("rules page unavailable — panel used throughout")
        e.requires_majority |= p_majority
        e.enrolment_required |= p_enrol
    else:
        if not rules_speaks_on_age and p_majority:
            e.requires_majority = True
            e.evidence.append(
                "rules silent on age; panel requires age of majority — using panel"
            )
        elif rules_speaks_on_age and p_majority and not e.requires_majority:
            e.evidence.append(
                "panel says age of majority but rules page does not — trusting rules"
            )
        if not rules_speaks_on_enrolment and p_enrol and not rules_declares_open:
            e.enrolment_required = True
            e.evidence.append(
                "rules silent on enrolment; panel says students-only — using panel"
            )
        elif not rules_speaks_on_enrolment and p_enrol and rules_declares_open:
            e.evidence.append(
                "panel says students-only but the rules page declares the event open "
                "— trusting rules"
            )
        elif rules_speaks_on_enrolment and not p_enrol:
            e.evidence.append(
                "panel omits the students-only gate but rules page states it — trusting rules"
            )

    e.region_limited = p_region and not re.search(
        r"excluding standard exceptions", " ".join(panel_items), re.I
    )

    # -- cash ---------------------------------------------------------------
    # Non-cash language is checked across the page copy *and* the rules, because
    # the "non-cash prizes" badge renders on the event page, not in the rules.
    blob = f"{prize_text}\n{rules_text}"
    if _ONLY_AWARD.search(blob):
        e.non_cash_only = True
        e.evidence.append(
            f"non-cash — {_ONLY_AWARD.search(blob).group(0).strip()!r}"
        )
    elif _CASH.search(blob):
        e.cash = True
        e.evidence.append(f"cash — {_CASH.search(blob).group(0).strip()!r}")

    # A cash claim we cannot put a number on is not a payout.
    amounts = dom_money(prize_text) + dom_money(rules_text)
    if prize_amount:
        amounts.append(prize_amount)
    if e.cash and amounts:
        e.cash_max = max(amounts)
    elif e.cash and not amounts:
        e.evidence.append("cash language present but no amount parsed")

    # -- verdict ------------------------------------------------------------
    reasons: list[str] = []
    age_ok = e.age_ok(profile.age)
    if age_ok is False:
        reasons.append(f"age {profile.age} outside {e.age_label}")
        return e, Verdict.BLOCKED_AGE, reasons
    if age_ok is None:
        reasons.append("age rule could not be determined")

    if e.enrolment_required and not profile.enrolled:
        reasons.append("requires an enrolled student")
        return e, Verdict.BLOCKED_ENROLMENT, reasons

    if profile.wants_cash and not e.cash:
        reasons.append(
            "no cash prize — credits/awards only"
            if e.non_cash_only
            else "cash not confirmed"
        )
        return e, Verdict.BLOCKED_MONEY, reasons

    if profile.wants_cash and e.cash and not e.cash_max:
        # The page talks about cash but names no figure — do not spend the
        # entrant's time on a payout we cannot size.
        reasons.append("cash mentioned but no prize amount could be confirmed")
        return e, Verdict.UNKNOWN, reasons

    if age_ok is None:
        return e, Verdict.UNKNOWN, reasons

    reasons.append(f"age {profile.age} ok ({e.age_label})")
    if e.cash:
        reasons.append(f"cash up to ${e.cash_max:,.0f}")
    return e, Verdict.ELIGIBLE, reasons
