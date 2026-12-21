"""Tests for KhojLostFound core logic (stdlib unittest only)."""

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from khoj import (  # noqa: E402
    ClaimError,
    DuplicateReportError,
    LostFoundBoard,
    ValidationError,
    score_pair,
)

TODAY = date.today()


def lost_wallet(board, **overrides):
    data = dict(
        title="Black wallet with college ID",
        description="Black leather wallet, college ID card and metro card inside",
        category="wallet",
        location="Central Library entrance",
        when=TODAY - timedelta(days=2),
        contact="owner@example.com",
    )
    data.update(overrides)
    return board.add_lost(**data)


def found_wallet(board, **overrides):
    data = dict(
        title="Black leather wallet",
        description="Found a black wallet containing an ID card near the library steps",
        category="wallet",
        location="Central Library steps",
        when=TODAY - timedelta(days=1),
        contact="finder@example.com",
        verification_question="What colour is the metro card inside?",
        verification_answer="green metro card",
    )
    data.update(overrides)
    return board.add_found(**data)


class ValidationTests(unittest.TestCase):
    def test_rejects_bad_category_future_date_and_contact(self):
        board = LostFoundBoard()
        with self.assertRaises(ValidationError):
            lost_wallet(board, category="vehicles")
        with self.assertRaises(ValidationError):
            lost_wallet(board, when=TODAY + timedelta(days=1))
        with self.assertRaises(ValidationError):
            lost_wallet(board, contact="not-a-contact")
        with self.assertRaises(ValidationError):
            lost_wallet(board, title="ab")
        with self.assertRaises(ValidationError):
            lost_wallet(board, description="short")

    def test_found_report_requires_verification_q_and_a(self):
        board = LostFoundBoard()
        with self.assertRaises(ValidationError):
            found_wallet(board, verification_question="")
        with self.assertRaises(ValidationError):
            found_wallet(board, verification_answer="")


class DuplicateTests(unittest.TestCase):
    def test_duplicate_open_report_rejected_but_resolved_allows_repost(self):
        board = LostFoundBoard()
        first = lost_wallet(board)
        with self.assertRaises(DuplicateReportError):
            lost_wallet(board)
        board.resolve(first.id)
        reposted = lost_wallet(board)  # same details, now allowed
        self.assertNotEqual(reposted.id, first.id)


class MatchingTests(unittest.TestCase):
    def test_real_match_ranks_first_with_breakdown_summing_to_score(self):
        board = LostFoundBoard()
        lost = lost_wallet(board)
        good = found_wallet(board)
        board.add_found(
            title="Red umbrella",
            description="Red folding umbrella left on a bench",
            category="accessories",
            location="Main gate bus stop",
            when=TODAY - timedelta(days=20),
            contact="9876501234",
            verification_question="What pattern is on the handle?",
            verification_answer="striped",
        )
        matches = board.matches_for(lost.id)
        self.assertTrue(matches)
        self.assertEqual(matches[0].report.id, good.id)
        self.assertGreater(matches[0].score, 50)
        self.assertAlmostEqual(
            sum(matches[0].breakdown.values()), matches[0].score, places=2
        )
        self.assertEqual(
            set(matches[0].breakdown), {"text", "category", "location", "time"}
        )
        # The unrelated umbrella is filtered out by the default threshold.
        self.assertEqual(len(matches), 1)

    def test_threshold_and_opposite_kind_only(self):
        board = LostFoundBoard()
        lost = lost_wallet(board)
        found_wallet(board)
        lost_wallet(board, title="Another black wallet", contact="other@example.com")
        # Only found reports are suggested for a lost report…
        self.assertTrue(
            all(m.report.kind == "found" for m in board.matches_for(lost.id, 0))
        )
        # …and an impossible threshold yields nothing.
        self.assertEqual(board.matches_for(lost.id, threshold=99.9), [])
        with self.assertRaises(ValidationError):
            board.matches_for(lost.id, threshold=101)

    def test_closer_time_and_location_score_higher(self):
        board = LostFoundBoard()
        lost = lost_wallet(board)
        near = found_wallet(board)
        far = found_wallet(
            board,
            title="Black wallet",
            location="Hostel block far away",
            when=TODAY - timedelta(days=30),
            contact="far@example.com",
        )
        self.assertGreater(score_pair(lost, near).score, score_pair(lost, far).score)

    def test_resolved_reports_are_not_matched(self):
        board = LostFoundBoard()
        lost = lost_wallet(board)
        found = found_wallet(board)
        board.resolve(found.id)
        self.assertEqual(board.matches_for(lost.id), [])
        board.resolve(lost.id)
        self.assertEqual(board.matches_for(lost.id), [])


class ClaimTests(unittest.TestCase):
    def test_public_view_hides_verification_answer(self):
        board = LostFoundBoard()
        found_wallet(board)
        public = board.list_reports(kind="found")[0]
        self.assertNotIn("verification_answer", public)
        self.assertNotIn("green", str(public).lower())
        self.assertIn("verification_question", public)

    def test_correct_answer_resolves_found_and_linked_lost(self):
        board = LostFoundBoard()
        lost = lost_wallet(board)
        found = found_wallet(board)
        claimed = board.claim(
            found.id,
            "It has a GREEN metro card!",  # case/punctuation-insensitive
            "owner@example.com",
            lost_id=lost.id,
        )
        self.assertEqual(claimed.status, "resolved")
        self.assertEqual(board.get(lost.id).status, "resolved")
        with self.assertRaises(ClaimError):  # cannot claim twice
            board.claim(found.id, "green metro card", "owner@example.com")

    def test_wrong_answers_lock_after_three_attempts(self):
        board = LostFoundBoard()
        found = found_wallet(board)
        for _ in range(3):
            with self.assertRaises(ClaimError):
                board.claim(found.id, "blue card", "guess@example.com")
        # Even the correct answer is refused once locked.
        with self.assertRaises(ClaimError):
            board.claim(found.id, "green metro card", "owner@example.com")
        self.assertEqual(board.get(found.id).status, "open")

    def test_cannot_claim_a_lost_report(self):
        board = LostFoundBoard()
        lost = lost_wallet(board)
        with self.assertRaises(ClaimError):
            board.claim(lost.id, "anything", "owner@example.com")


if __name__ == "__main__":
    unittest.main()
