"""KhojLostFound — campus lost & found with fuzzy matching.

Core idea
---------
A lost report and a found report rarely use identical words, are filed
from slightly different places, and on different days.  Exact search
therefore misses real matches.  This module scores every opposite-kind
pair on four independent signals and combines them into one ranked,
explainable score:

    text      token Jaccard + difflib title similarity   (weight 0.45)
    category  exact category match                       (weight 0.20)
    location  token overlap of the location strings      (weight 0.20)
    time      closeness of the two dates (decay)         (weight 0.15)

Claim safety
------------
The finder sets a verification question about a hidden detail
(e.g. "What sticker is on the lid?").  The answer is stored on the
report but is *never* exposed through :meth:`Report.to_public_dict`.
A claimant must answer it (normalised comparison) before the item can
be marked resolved.  Three wrong answers lock further claim attempts
on that report, which blunts guessing.

Python 3.12 standard library only.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

__all__ = [
    "CATEGORIES",
    "ClaimError",
    "DuplicateReportError",
    "KhojError",
    "LostFoundBoard",
    "Match",
    "Report",
    "ValidationError",
    "score_pair",
    "tokenize",
]

CATEGORIES = frozenset(
    {
        "electronics",
        "documents",
        "keys",
        "wallet",
        "bag",
        "clothing",
        "books",
        "accessories",
        "other",
    }
)

KINDS = frozenset({"lost", "found"})
STATUSES = frozenset({"open", "resolved"})

# Scoring weights; they sum to 1.0 so the total reads as a percentage.
WEIGHTS = {"text": 0.45, "category": 0.20, "location": 0.20, "time": 0.15}

DEFAULT_THRESHOLD = 35.0  # percent
MAX_CLAIM_ATTEMPTS = 3

_STOPWORDS = frozenset(
    "a an the and or of in on at near my i it is was with to from".split()
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class KhojError(Exception):
    """Base class for all KhojLostFound errors."""


class ValidationError(KhojError, ValueError):
    """A report or claim failed validation."""


class DuplicateReportError(KhojError):
    """An (effectively) identical open report already exists."""


class ClaimError(KhojError):
    """A claim was rejected (wrong answer, locked, already resolved…)."""


def tokenize(text: str) -> set[str]:
    """Lowercase alphanumeric tokens, minus stopwords."""
    return {t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS}


def _normalise(text: str) -> str:
    return " ".join(_TOKEN_RE.findall(text.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _validate_contact(contact: str) -> str:
    contact = contact.strip()
    digits = sum(ch.isdigit() for ch in contact)
    if "@" in contact:
        local, _, domain = contact.partition("@")
        if not local or "." not in domain:
            raise ValidationError(f"contact email looks invalid: {contact!r}")
    elif digits < 7:
        raise ValidationError(
            "contact must be an email address or a phone number (7+ digits)"
        )
    return contact


@dataclass
class Report:
    """One lost or found report."""

    kind: str  # "lost" | "found"
    title: str
    description: str
    category: str
    location: str
    when: date
    contact: str
    verification_question: str = ""
    # Hidden detail only the real owner would know. Never shown publicly.
    verification_answer: str = ""
    status: str = "open"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    claim_attempts: int = 0

    def __post_init__(self) -> None:
        self.kind = str(self.kind).strip().lower()
        self.title = str(self.title).strip()
        self.description = str(self.description).strip()
        self.category = str(self.category).strip().lower()
        self.location = str(self.location).strip()
        self.verification_question = str(self.verification_question).strip()
        self.verification_answer = str(self.verification_answer).strip()
        self.status = str(self.status).strip().lower()

        if self.kind not in KINDS:
            raise ValidationError(f"kind must be one of {sorted(KINDS)}, got {self.kind!r}")
        if len(self.title) < 3:
            raise ValidationError("title must be at least 3 characters")
        if len(self.description) < 10:
            raise ValidationError("description must be at least 10 characters")
        if self.category not in CATEGORIES:
            raise ValidationError(
                f"category must be one of {sorted(CATEGORIES)}, got {self.category!r}"
            )
        if len(self.location) < 3:
            raise ValidationError("location must be at least 3 characters")
        if not isinstance(self.when, date):
            raise ValidationError("when must be a datetime.date")
        if self.when > date.today():
            raise ValidationError("date cannot be in the future")
        self.contact = _validate_contact(str(self.contact))
        if self.status not in STATUSES:
            raise ValidationError(f"status must be one of {sorted(STATUSES)}")
        if self.kind == "found":
            # A found item must be claimable only by someone who knows a
            # hidden detail, so both halves of the check are mandatory.
            if len(self.verification_question) < 5:
                raise ValidationError(
                    "found reports need a verification question (hidden detail)"
                )
            if len(self.verification_answer) < 2:
                raise ValidationError(
                    "found reports need a verification answer (kept hidden)"
                )

    # -- views ---------------------------------------------------------
    def to_public_dict(self) -> dict:
        """Everything safe to show on a public board.

        Deliberately excludes ``verification_answer`` (and the raw claim
        counter).  The question is public — the claimant needs to see
        what to answer — the answer is not.
        """
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "location": self.location,
            "date": self.when.isoformat(),
            "contact": self.contact,
            "verification_question": self.verification_question,
            "status": self.status,
        }

    def duplicate_key(self) -> tuple:
        """Identity used for duplicate detection (open reports only)."""
        return (
            self.kind,
            _normalise(self.title),
            self.category,
            _normalise(self.location),
            self.when.isoformat(),
            _normalise(self.contact),
        )


@dataclass(frozen=True)
class Match:
    """A scored candidate pairing, with the per-signal breakdown."""

    report: Report  # the opposite-kind report being suggested
    score: float  # 0..100
    breakdown: dict  # signal -> points contributed (sums to score)

    def explain(self) -> str:
        parts = ", ".join(
            f"{name} {points:.1f}" for name, points in self.breakdown.items()
        )
        return f"{self.score:.1f}%  ({parts})"


def score_pair(a: Report, b: Report) -> Match:
    """Score how likely ``b`` is the counterpart of ``a`` (0..100).

    The score is symmetric in the two reports.  ``Match.report`` is
    ``b`` — the candidate being suggested for ``a``.
    """
    # Text: Jaccard over title+description tokens catches shared
    # vocabulary; difflib on the titles catches typos / word order.
    tokens_a = tokenize(f"{a.title} {a.description}")
    tokens_b = tokenize(f"{b.title} {b.description}")
    jaccard = _jaccard(tokens_a, tokens_b)
    title_ratio = SequenceMatcher(
        None, _normalise(a.title), _normalise(b.title)
    ).ratio()
    text = 0.65 * jaccard + 0.35 * title_ratio

    category = 1.0 if a.category == b.category else 0.0

    location = _jaccard(tokenize(a.location), tokenize(b.location))
    if _normalise(a.location) == _normalise(b.location):
        location = 1.0

    # Time: same day = 1, decaying smoothly; ~0.5 at a week apart,
    # ~0.2 at a month.  A found item dated before it was lost is
    # suspicious but not impossible (misremembered dates), so it is
    # penalised through the same distance rather than hard-rejected.
    days = abs((a.when - b.when).days)
    time_score = 1.0 / (1.0 + days / 7.0)

    signals = {
        "text": text,
        "category": category,
        "location": location,
        "time": time_score,
    }
    breakdown = {
        name: round(100.0 * WEIGHTS[name] * value, 2)
        for name, value in signals.items()
    }
    return Match(report=b, score=round(sum(breakdown.values()), 2), breakdown=breakdown)


class LostFoundBoard:
    """In-memory board of reports with matching and claim flow."""

    def __init__(self) -> None:
        self._reports: dict[str, Report] = {}

    # -- adding --------------------------------------------------------
    def add_report(self, report: Report) -> Report:
        for existing in self._reports.values():
            if existing.status == "open" and existing.duplicate_key() == report.duplicate_key():
                raise DuplicateReportError(
                    f"duplicate of open report {existing.id} "
                    f"({existing.kind}: {existing.title!r})"
                )
        if report.id in self._reports:  # caller supplied a colliding id
            report.id = uuid.uuid4().hex[:8]
        self._reports[report.id] = report
        return report

    def add_lost(self, **kwargs) -> Report:
        return self.add_report(Report(kind="lost", **kwargs))

    def add_found(self, **kwargs) -> Report:
        return self.add_report(Report(kind="found", **kwargs))

    # -- reading -------------------------------------------------------
    def get(self, report_id: str) -> Report:
        try:
            return self._reports[report_id]
        except KeyError:
            raise KhojError(f"no report with id {report_id!r}") from None

    def list_reports(self, kind: str | None = None, status: str = "open") -> list[dict]:
        """Public dicts only — verification answers never leave here."""
        return [
            r.to_public_dict()
            for r in self._reports.values()
            if (kind is None or r.kind == kind) and r.status == status
        ]

    # -- matching ------------------------------------------------------
    def matches_for(
        self, report_id: str, threshold: float = DEFAULT_THRESHOLD, limit: int = 10
    ) -> list[Match]:
        """Ranked opposite-kind, still-open matches at/above threshold."""
        if not 0 <= threshold <= 100:
            raise ValidationError("threshold must be between 0 and 100")
        source = self.get(report_id)
        if source.status != "open":
            return []
        wanted = "found" if source.kind == "lost" else "lost"
        scored = [
            score_pair(source, candidate)
            for candidate in self._reports.values()
            if candidate.kind == wanted and candidate.status == "open"
        ]
        ranked = sorted(
            (m for m in scored if m.score >= threshold),
            key=lambda m: m.score,
            reverse=True,
        )
        return ranked[:limit]

    # -- claim flow ----------------------------------------------------
    def claim(
        self,
        found_id: str,
        answer: str,
        claimant_contact: str,
        lost_id: str | None = None,
    ) -> Report:
        """Verify a claim on a found item; resolve it on success.

        The claimant must answer the finder's hidden-detail question.
        Comparison is normalised (case/punctuation-insensitive) and
        also accepts an answer whose tokens cover the stored answer,
        so "a red sticker" matches "red sticker".
        """
        found = self.get(found_id)
        if found.kind != "found":
            raise ClaimError("only a found report can be claimed")
        if found.status != "open":
            raise ClaimError(f"report {found_id} is already {found.status}")
        _validate_contact(str(claimant_contact))
        if found.claim_attempts >= MAX_CLAIM_ATTEMPTS:
            raise ClaimError(
                "claim attempts locked after "
                f"{MAX_CLAIM_ATTEMPTS} wrong answers; contact the finder directly"
            )
        if not str(answer).strip():
            raise ValidationError("claim answer must not be empty")

        expected = tokenize(found.verification_answer) or set(
            _TOKEN_RE.findall(found.verification_answer.lower())
        )
        given = tokenize(str(answer)) or set(_TOKEN_RE.findall(str(answer).lower()))
        correct = bool(expected) and expected <= given

        if not correct:
            found.claim_attempts += 1
            remaining = MAX_CLAIM_ATTEMPTS - found.claim_attempts
            raise ClaimError(
                f"verification answer did not match ({remaining} attempt(s) left)"
            )

        found.status = "resolved"
        if lost_id is not None:
            lost = self.get(lost_id)
            if lost.kind == "lost" and lost.status == "open":
                lost.status = "resolved"
        return found

    def resolve(self, report_id: str) -> Report:
        """Mark a report resolved without a claim (e.g. owner found it)."""
        report = self.get(report_id)
        report.status = "resolved"
        return report
