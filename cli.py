"""CLI demo for KhojLostFound.

Usage:
    python3 cli.py            # seeded demo (default)
    python3 cli.py demo       # same, explicit
    python3 cli.py --help
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from khoj import ClaimError, LostFoundBoard


def build_demo_board() -> LostFoundBoard:
    today = date.today()
    board = LostFoundBoard()

    board.add_lost(
        title="Black wallet with college ID",
        description="Black leather wallet, college ID card and metro card inside",
        category="wallet",
        location="Central Library entrance",
        when=today - timedelta(days=2),
        contact="devojeet@example.com",
    )
    board.add_lost(
        title="Blue water bottle",
        description="Steel blue bottle with a dent near the cap",
        category="accessories",
        location="CSE block lecture hall 3",
        when=today - timedelta(days=1),
        contact="9876543210",
    )

    board.add_found(
        title="Black leather wallet",
        description="Found a black wallet containing an ID card near the library steps",
        category="wallet",
        location="Central Library steps",
        when=today - timedelta(days=1),
        contact="finder@example.com",
        verification_question="What colour is the metro card inside?",
        verification_answer="green metro card",
    )
    board.add_found(
        title="Red umbrella",
        description="Red folding umbrella left on a bench",
        category="accessories",
        location="Main gate bus stop",
        when=today - timedelta(days=6),
        contact="9876501234",
        verification_question="What pattern is on the handle?",
        verification_answer="striped handle",
    )
    return board


def run_demo() -> None:
    board = build_demo_board()

    print("=== Open reports (public view — hidden answers are never shown) ===")
    for report in board.list_reports():
        print(
            f"[{report['id']}] {report['kind'].upper():5} {report['title']} "
            f"— {report['location']} ({report['date']})"
        )

    lost = [r for r in board.list_reports(kind="lost")]
    print("\n=== Ranked matches for each lost report ===")
    best = None
    for report in lost:
        print(f"\nLost: {report['title']}")
        matches = board.matches_for(report["id"])
        if not matches:
            print("  (no matches above threshold)")
        for match in matches:
            print(f"  -> {match.report.title}: {match.explain()}")
            if best is None:
                best = (report["id"], match.report.id)

    if best is None:
        return
    lost_id, found_id = best
    print("\n=== Claim flow ===")
    print("Wrong answer first (guessing is limited to 3 attempts):")
    try:
        board.claim(found_id, "blue card", "devojeet@example.com", lost_id=lost_id)
    except ClaimError as exc:
        print(f"  rejected: {exc}")

    print("Correct hidden-detail answer:")
    claimed = board.claim(
        found_id, "It has a green metro card", "devojeet@example.com", lost_id=lost_id
    )
    print(f"  claimed '{claimed.title}' -> status: {claimed.status}")
    print(f"  linked lost report -> status: {board.get(lost_id).status}")


def main() -> None:
    parser = argparse.ArgumentParser(description="KhojLostFound CLI demo")
    parser.add_argument(
        "command", nargs="?", default="demo", choices=["demo"],
        help="run the seeded demo (default)",
    )
    parser.parse_args()
    run_demo()


if __name__ == "__main__":
    main()
