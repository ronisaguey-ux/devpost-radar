"""Devpost Radar — find hackathons a given person can actually win.

The problem this solves: Devpost's *eligibility panel* and its *rules page*
disagree often enough that you cannot trust either one alone, and the headline
prize figure is frequently non-cash.  Reading 34 events by hand every day is
tedious and error-prone; this tool does it in one command and says exactly which
events are worth entering for a specific person.

Zero third-party dependencies: standard library only, so it runs anywhere.
"""
from .classify import Eligibility, Profile, Verdict, assess
from .pipeline import Event, scan

__all__ = ["scan", "Event", "Profile", "Eligibility", "Verdict", "assess"]
__version__ = "1.0.0"
