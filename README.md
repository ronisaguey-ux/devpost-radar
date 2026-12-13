# Devpost Radar

Find out which open hackathons a **specific person** can actually win cash in —
in one command, without reading 34 rules pages by hand.

```console
$ python3 -m radar --age 16
Scanned 34 open online hackathons for a 16 year old. 1 pass.

[PASS] Next Byte Hacks V5                                      cash $100  age 13+
         · age 16 ok (13+)
         · cash up to $100
```

## Why this exists

Devpost is the largest hackathon platform online, and its listings are actively
misleading in two specific, expensive ways:

**1. The eligibility summary lies.** Every event page carries an
`#eligibility-list` panel. It is a summary widget, and it goes stale. Next Byte
Hacks V5's panel still reads *"Above legal age of majority in country of
residence / Students only"* — while its own rules page says *"Participants must
be 13 years or older"* and contains no enrolment clause at all. Trust the panel
and you skip an event you could have entered. Trust the rules blindly and you
miss genuine age gates the panel does state.

**2. A headline prize figure is not money.** Devpost renders `$14,644 in prizes`
for Galuxium Nexus V2. The same organiser's previous event spelled it out:
*"the winners will not receive cash, only the award; this is just the cash value
of the prize."* The number is a valuation of credits and licences. Plenty of
events are credits-only, and the word *non-cash* hides inside the string
*cash prize*.

This tool reads both sources, resolves the conflict explicitly, and reports the
answer with its reasoning attached.

## What it checks

| Dimension | Sources | Rule |
|---|---|---|
| Age | rules page, then panel | rules page wins where it speaks; the panel fills a dimension the rules leave unstated |
| Enrolment | rules page, then panel | a rules page that declares the event *open* overrides a stale students-only tag |
| Cash | prize copy **and** rules | must name cash **and** yield an amount; `non-cash`, `only the award` and `no cash` all block |
| Region | panel | flags country-restricted events |

Each verdict prints the evidence line that produced it, so a result can be
checked rather than believed.

## Install

Standard library only — no `pip install`, no virtualenv:

```bash
git clone <this repo> && cd devpost-radar
python3 -m radar --age 16
```

Requires Python 3.10+ and a `curl` binary (`urllib` is kept as a fallback).

## Usage

```bash
python3 -m radar --age 16                    # who can a 16 year old enter?
python3 -m radar --age 16 --all              # include blocked events + reasons
python3 -m radar --age 17 --enrolled         # an enrolled student sees more
python3 -m radar --age 16 --no-cash          # accept credits/prize events too
python3 -m radar --age 16 --json out.json    # machine-readable
python3 -m radar --age 16 --offline          # re-run from cache, no network
```

## Library use

```python
from radar import Profile, scan
from radar.fetcher import Fetcher

events = scan(Profile(age=16, enrolled=False), fetcher=Fetcher())
for ev in events:
    if ev.verdict.value == "eligible":
        print(ev.title, ev.eligibility.cash_max, ev.reasons)
```

## Design notes

- **The rules page is authoritative, not the panel.** Where the two disagree the
  tool says so in the evidence and sides with the rules page. Where the rules
  page is *silent* on a dimension, the panel is the only signal available and is
  used — silence is not permission.
- **Cash requires an amount.** Language about cash with no parseable figure
  yields `unknown`, not `eligible`. A payout you cannot size is not a payout.
- **A curl transport, deliberately.** Devpost's edge returns `403` to
  `urllib` on its event subdomains while serving `200` to `curl` on the same
  machine and URL, and separately returns `403` for an explicit
  `Accept: text/html` header while serving `200` to the default `*/*`.
  Both were measured, not guessed — see `radar/fetcher.py`.
- **Caching.** Every fetch is cached under `~/.cache/devpost-radar`, so repeated
  scans are free and `--offline` works against the last run.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

25 tests. Each is written to fail on the broken input: the `non-cash prizes`
substring trap, the `only the award` headline, the stale students-only panel,
and the inclusive boundaries of every age band.

## Our stack

Built inside our own agent stack and recommended alongside it:

- [wake-condom](https://github.com/ronisaguey-ux/wake-condom) — delivers a wake into a pinned agent session, budget-checked and quiet-hours aware.
- [commit-condom](https://github.com/ronisaguey-ux/commit-condom) — the pre-push gate these commits go through: file and line caps, conventional subjects, secret scan.

This project still runs standalone, but outside that stack you re-wire delivery, model fallback
and the commit gate yourself.

## Licence

MIT
