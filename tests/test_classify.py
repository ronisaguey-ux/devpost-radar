"""Tests for the classification engine.

Every check here is written so that it FAILS on the broken input.  A grader that
cannot fail measures nothing, so each test names the real-world case it protects
and the exact misreading it would otherwise produce.
"""
from __future__ import annotations

import unittest

from radar.classify import (
    Eligibility,
    Profile,
    Verdict,
    assess,
    extract_panel_eligibility,
    extract_rules_eligibility,
)
from radar import dom


PANEL_MAJORITY = ["Above legal age of majority in country of residence"]
PANEL_STUDENTS = [
    "Above legal age of majority in country of residence",
    "Students only",
]
PANEL_OPEN = ["Above legal age of majority in country of residence"]


class TestDom(unittest.TestCase):
    def test_list_items_reads_the_eligibility_panel(self):
        html = (
            '<ul id="eligibility-list" class="no-bullet">'
            "<li>Ages 13 to 19 only</li><li>High school students only</li></ul>"
        )
        self.assertEqual(
            dom.list_items(html, "eligibility-list"),
            ["Ages 13 to 19 only", "High school students only"],
        )

    def test_list_items_ignores_a_nested_list(self):
        html = (
            '<ul id="eligibility-list"><li>outer <ul><li>inner</li></ul></li>'
            "<li>second</li></ul>"
        )
        items = dom.list_items(html, "eligibility-list")
        self.assertIn("second", items)
        self.assertEqual(len(items), 2, "nested <ul> must not truncate the outer list")

    def test_money_amounts_parses_and_orders(self):
        self.assertEqual(dom.money_amounts("$25,000 cash and $1,250 more"),
                         [25000.0, 1250.0])

    def test_to_text_strips_scripts_and_styles(self):
        text = dom.to_text(
            "<html><head><style>p{color:red}</style>"
            "<script>var x='age of majority'</script></head>"
            "<body><p>Hello</p></body></html>"
        )
        self.assertIn("Hello", text)
        self.assertNotIn("age of majority", text,
                         "script contents must not leak into the rules text")


class TestRulesParsing(unittest.TestCase):
    def test_majority_phrasing(self):
        e = extract_rules_eligibility(
            "To be eligible you must be the older of 18 years old or the age of "
            "majority in your jurisdiction."
        )
        self.assertTrue(e.requires_majority)

    def test_explicit_teen_floor_beats_majority_absence(self):
        e = extract_rules_eligibility(
            "Open to participants worldwide. Participants must be 13 years or "
            "older, or the minimum age required in their region."
        )
        self.assertFalse(e.requires_majority)
        self.assertEqual(e.age_min, 13)

    def test_range(self):
        e = extract_rules_eligibility("Open to students ages 13-18 (middle and high school).")
        self.assertEqual((e.age_min, e.age_max), (13, 18))

    def test_all_ages(self):
        e = extract_rules_eligibility(
            "Participation is open to builders of all ages globally."
        )
        self.assertTrue(e.all_ages)

    def test_enrolment_detected(self):
        e = extract_rules_eligibility(
            "Open to all middle school, high school, and college undergraduate "
            "students (ages 13 to 22) currently enrolled in school anywhere."
        )
        self.assertTrue(e.enrolment_required)

    def test_enrolment_escape_is_not_a_gate(self):
        # "students are welcome" invites students; it does not exclude others.
        e = extract_rules_eligibility(
            "Open to everyone. Students are welcome and we encourage first-timers."
        )
        self.assertFalse(e.enrolment_required)


class TestPanel(unittest.TestCase):
    def test_panel_majority(self):
        maj, enrol, _ = extract_panel_eligibility(PANEL_MAJORITY)
        self.assertTrue(maj)

    def test_panel_students(self):
        _, enrol, _ = extract_panel_eligibility(PANEL_STUDENTS)
        self.assertTrue(enrol)


class TestCashVerdicts(unittest.TestCase):
    """The cash test is where a careless regex costs real time."""

    def test_non_cash_prizes_is_not_cash(self):
        # "non-cash prizes" CONTAINS the substring "cash prize".  A naive regex
        # certifies a credits-only event as payable.
        e = extract_rules_eligibility("")
        _, verdict, _ = assess(
            profile=Profile(age=16),
            panel_items=[],
            rules_text="Open to all ages. " + "x" * 500,
            prize_amount=5000,
            prize_text="12 non-cash prizes",
        )
        self.assertIs(verdict, Verdict.BLOCKED_MONEY)

    def test_only_the_award_language_blocks(self):
        # Galuxium Nexus V1's exact wording: a $14,644 headline that pays nothing.
        _, verdict, _ = assess(
            profile=Profile(age=16),
            panel_items=[],
            rules_text="Open to all ages. " + "x" * 500,
            prize_amount=14644,
            prize_text=(
                "Note that the winners will not receive cash, only the award; "
                "this is just the cash value of the prize."
            ),
        )
        self.assertIs(verdict, Verdict.BLOCKED_MONEY)

    def test_real_cash_passes(self):
        _, verdict, reasons = assess(
            profile=Profile(age=16),
            panel_items=[],
            rules_text=(
                "Open to participants worldwide. Participants must be 13 years or "
                "older. " + "x" * 400
            ),
            prize_amount=100,
            prize_text="First Place Overall $50 in cash 1 winner",
        )
        self.assertIs(verdict, Verdict.ELIGIBLE, reasons)

    def test_cash_without_an_amount_is_not_eligible(self):
        _, verdict, _ = assess(
            profile=Profile(age=16),
            panel_items=[],
            rules_text="Open to all. " + "x" * 500,
            prize_amount=0,
            prize_text="Compete for cash prizes and recognition!",
        )
        self.assertIs(verdict, Verdict.UNKNOWN)


class TestPanelVersusRules(unittest.TestCase):
    """The behaviour the tool exists for."""

    def test_stale_students_panel_yields_to_an_open_rules_page(self):
        # Next Byte Hacks V5: panel says students-only, rules say 13+ worldwide.
        rules = (
            "Eligibility\nOpen to participants worldwide.\n"
            "\u2022 Participants must be 13 years or older, or the minimum age "
            "required in their region.\n" + "x" * 400
        )
        e, verdict, reasons = assess(
            profile=Profile(age=16, enrolled=False),
            panel_items=PANEL_STUDENTS,
            rules_text=rules,
            prize_amount=100,
            prize_text="$50 in cash",
        )
        self.assertIs(verdict, Verdict.ELIGIBLE, reasons)
        self.assertFalse(e.enrolment_required)

    def test_panel_age_gate_applies_when_rules_are_silent_on_age(self):
        _, verdict, _ = assess(
            profile=Profile(age=16),
            panel_items=PANEL_MAJORITY,
            rules_text="Some rules with no age wording at all. " + "x" * 500,
            prize_amount=1000,
            prize_text="$1000 in cash",
        )
        self.assertIs(verdict, Verdict.BLOCKED_AGE)

    def test_rules_age_gate_beats_an_open_panel(self):
        _, verdict, _ = assess(
            profile=Profile(age=16),
            panel_items=[],
            rules_text=(
                "You must be the older of 18 years old or the age of majority. "
                + "x" * 400
            ),
            prize_amount=1000,
            prize_text="$1000 in cash",
        )
        self.assertIs(verdict, Verdict.BLOCKED_AGE)


class TestProfileGate(unittest.TestCase):
    def test_enrolled_student_can_take_student_events(self):
        rules = (
            "Open to all middle school and high school students currently "
            "enrolled in school. Ages 13 to 22. " + "x" * 400
        )
        _, verdict, reasons = assess(
            profile=Profile(age=18, enrolled=True),
            panel_items=[],
            rules_text=rules,
            prize_amount=500,
            prize_text="$500 in cash",
        )
        self.assertIs(verdict, Verdict.ELIGIBLE, reasons)

    def test_dropout_is_blocked_from_student_events(self):
        rules = (
            "Open to all high school students currently enrolled in school. "
            "Ages 13 to 22. " + "x" * 400
        )
        _, verdict, reasons = assess(
            profile=Profile(age=16, enrolled=False),
            panel_items=[],
            rules_text=rules,
            prize_amount=500,
            prize_text="$500 in cash",
        )
        self.assertIs(verdict, Verdict.BLOCKED_ENROLMENT, reasons)

    def test_profile_cli_roundtrip(self):
        p = Profile.from_cli("age=16,enrolled=false,country=us")
        self.assertEqual((p.age, p.enrolled, p.country), (16, False, "US"))


class TestAgeBoundaries(unittest.TestCase):
    def test_exactly_18_passes_majority(self):
        e = Eligibility(requires_majority=True)
        self.assertTrue(e.age_ok(18))

    def test_17_fails_majority(self):
        e = Eligibility(requires_majority=True)
        self.assertFalse(e.age_ok(17))

    def test_range_bounds_are_inclusive(self):
        e = Eligibility(age_min=13, age_max=19)
        self.assertTrue(e.age_ok(13))
        self.assertTrue(e.age_ok(19))
        self.assertFalse(e.age_ok(12))
        self.assertFalse(e.age_ok(20))


if __name__ == "__main__":
    unittest.main(verbosity=2)
