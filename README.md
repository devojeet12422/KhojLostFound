# KhojLostFound

**▶ Live demo:** [https://devojeet12422.github.io/khoj-lost-found.html](https://devojeet12422.github.io/khoj-lost-found.html) — try it in your browser, no sign-in. The demo re-implements the core logic in JavaScript for instant access; this repo holds the full Python version.

Campus lost & found with **fuzzy matching** between lost and found reports,
plus a **claim-verification** flow so an item is only handed over to someone
who knows a hidden detail about it.

> Status: built and tested locally. **Not on GitHub yet** — this folder is
> ready to become its own repository (suggested name: `KhojLostFound`).

## Problem

On a campus, lost items are announced in scattered WhatsApp groups and
notice boards. The owner writes *"black wallet with college ID, lost near
library"*; the finder writes *"found a black leather wallet by the library
steps"*. Exact keyword search misses that these are the same wallet, and
when someone does claim an item there is no check that it is really theirs.

## Solution

Every lost report is scored against every open found report (and vice
versa) on four independent signals, combined into one explainable score:

| Signal | How it is computed | Weight |
|---|---|---|
| Text | Token Jaccard over title+description, blended with `difflib` title similarity (typos / word order) | 45% |
| Category | Exact match from a fixed category list | 20% |
| Location | Token overlap of the location strings | 20% |
| Time | Date closeness with smooth decay: `1 / (1 + days/7)` | 15% |

Matches at or above a threshold (default 35%) are returned ranked, each
with its per-signal breakdown, so a human can see *why* two reports were
paired instead of trusting a black box.

For claims, the finder must set a verification question about a hidden
detail (e.g. *"What colour is the metro card inside?"*). The question is
public; the answer is stored but **never exposed** in the public view of a
report. A claimant must answer it (case/punctuation-insensitive) to resolve
the item; three wrong answers lock further attempts to blunt guessing.

## Features

- Report lost/found items: title, description, category, location, date, contact
- Validation: fixed category list, no future dates, email/phone contact,
  minimum lengths, found reports must carry a verification Q&A
- Duplicate detection for identical open reports (re-posting after
  resolution is allowed)
- Ranked fuzzy matches with score breakdown and configurable threshold
- Claim flow with hidden-detail verification, attempt lockout, and
  resolving the linked lost report together with the found one
- Public view that structurally cannot leak the verification answer
- CLI demo and a single-file offline browser demo
  (`../demos/khoj-lost-found.html`) mirroring the same scoring in JS
- Zero dependencies: Python 3.12 standard library only

## Architecture

```
khoj-lost-found/
├── khoj.py            # core logic: Report, score_pair, LostFoundBoard
├── cli.py             # seeded CLI demo (matches + claim flow)
├── tests/
│   └── test_khoj.py   # unittest suite (validation, matching, claims…)
├── requirements.txt   # stdlib only — intentionally empty of packages
├── LICENSE            # MIT, Devojeet Dey
└── README.md
```

- `Report` is a dataclass that validates itself in `__post_init__`, so an
  invalid report cannot exist in the system.
- `score_pair(a, b)` is a pure function returning a `Match` with the total
  score and breakdown — easy to unit-test and to port (the JS demo mirrors
  the same signals and weights).
- `LostFoundBoard` holds reports in memory and owns the state transitions:
  `add_lost` / `add_found` → `matches_for` → `claim` / `resolve`.
  Persistence (SQLite/JSON) would slot in behind this class without
  touching the scoring code.

## Run it

```bash
cd khoj-lost-found
python3 cli.py                       # seeded demo: matches + claim flow
python3 -m unittest discover -s tests -v
```

No installs needed. For the browser demo, open
`../demos/khoj-lost-found.html` — it works fully offline, lets you add your
own lost/found reports, shows ranked matches with score breakdowns, and
runs the claim-verification flow.

## Interview talking points

- **Why fuzzy, not exact search?** Owners and finders describe the same
  object differently. Token Jaccard handles shared vocabulary, `difflib`
  handles typos and reordered titles; neither alone is enough.
- **Why weighted signals with a breakdown?** A single opaque number can't
  be debugged or trusted. The breakdown shows, for example, that a pair
  scored on category+time but not location — and makes tuning weights a
  data conversation, not guesswork.
- **Why decay for time instead of a hard window?** Dates are misremembered.
  `1/(1+days/7)` gives same-day = 1, a week ≈ 0.5, a month ≈ 0.2 — old
  reports fade instead of abruptly disappearing.
- **Claim safety:** the verification answer never leaves the server side —
  `to_public_dict()` simply doesn't include it, and a test asserts the
  hidden detail doesn't appear anywhere in the public payload. Attempt
  lockout limits guessing; normalised token-subset comparison accepts
  "It has a GREEN metro card!" for the stored "green metro card".
- **Duplicate handling:** identity is (kind, normalised title, category,
  location, date, contact) among *open* reports only, so re-posting after
  resolution still works.
- **Trade-offs:** in-memory storage and O(n) scoring per query are fine at
  campus scale (hundreds of reports); both are isolated behind
  `LostFoundBoard`/`score_pair` so they can be replaced independently.

## Future work

- Persist reports (SQLite) and add a small web API (FastAPI) + auth
- Image upload with perceptual-hash / embedding similarity as a 5th signal
- Location from a campus map (building coordinates → distance score)
  instead of free-text token overlap
- Notifications when a new report crosses the match threshold
- Synonym handling ("mobile" ↔ "phone") via a small domain dictionary or
  sentence embeddings
- Admin/moderation view and expiry of stale reports

## License

MIT © Devojeet Dey — see [LICENSE](LICENSE).
