# JobWatch modernization: design and resume ledger

Tracking issue: [#10](https://github.com/jongjoo/jobwatch/issues/10). This is an incremental migration, not a rewrite. Preserve all public-only access rules, current KST schedules, history and report compatibility. Do not store private profiles or notification history. No external service, new permissions, cost or destructive migration without explicit approval.

## Current baseline (2026-12-17, main e2c2ad8)

| Metric | Morning 49950450160 | Evening 50023892926 |
|---|---:|---:|
| Generated KST | 10:32:22 | 18:53:31 |
| Link sources | 18/25 | 16/25 |
| Core eligible / planned / attempted / matched | 50 / 42 / 36 / 13 | 51 / 41 / 34 / 13 |
| First-time eligible / attempted / matched | 70 / 4 / 3 | 71 / 5 / 2 |
| All detail attempts / matched | 79 / 34 | 78 / 32 |
| Overall recall | unknown | unknown |

Evening candidate index: 433 rows; 355 not attempted, 32 matched details, 46 attempted but not matched. Existing attempts 75/78, new-record attempts 3/78; first-time attempts are a separate metric. Twelve core Coupang candidates were blocked by access restrictions; never bypass these. Samsung, KOFIA, KB Bank, KBFG, Hyundai Capital, Kakao Mobility and Shinhan Securities repeatedly lacked links. NAVER and Kakao dropped to zero in evening. Both scheduled reports missed deadlines; evening was recovered by deployment push. Observations are not an independent census.

## Target design and constraints

Keep a modular Python monolith on GitHub Actions and existing JSON storage. Separate pure contracts, I/O and orchestration incrementally. No database/server migration justified at current scale.

1. **Control plane:** schedule gate and actual trigger/run timing, compact health projection, persisted failure reason and explicit recovery state. Distinguish scheduled slot due, snapshot available, quality and successful Git push; no retrospective timestamp fabrication.
2. **Collection plane:** reusable HTTP/browser transport with per-origin restriction stop, bounded retries and time budgets; source-specific list/detail adapters implementing normalized observations. Share by verified vendor family, not by assumed HTML equivalence. Retain generic fallback only where independently supported.
3. **Verification plane:** deterministic role classification, stable identity and normalized fields, explicit evidence and uncertainty, fair bounded queue with first-time, closing, overdue and recheck lanes. Retain all candidates; never conflate blocked or deferred with successful attempts.
4. **Persistence plane:** existing state, reports and immutable history remain compatible; project small health metadata without candidate content. Separate observation/verification timestamps and event identity. Evaluate SQLite only if measured growth warrants it.
5. **Agent plane:** short recurring prompt, read main AGENTS and this ledger as needed, resume active PR first, investigate only relevant files. Briefing still verifies official details and searches independently on regular rounds. Private matching preferences stay outside repo.

## Ordered phases and acceptance gates

Progress is the number of production-verified phases out of seven; separate implementation, CI, merge and production status. A phase may be split into multiple small PRs. Do not inflate percentages by counting drafts or partial work. Targets are goals, not measured coverage.

| ID | Work | Acceptance gate | Status |
|---|---|---|---|
| P0-A | Compact health projection and resume ledger | Unit tests including missing/stale/manual/malformed inputs; validate workflow run/code/slot identity; same-commit health and report blobs; first real deployed run proves projection matches existing reports and size is materially smaller; only then opt in to lightweight ops reads | Production verified |
| P0-B | Scheduling/persistence reliability | Measure actual scheduled trigger latency vs execution and saved time; explicit missing/late/partial; deterministic slot boundary, wrong-slot and no-list cases; no forced duplicate full run; report on-time rate over at least 7 days. Independent wake-up or schedule changes require user approval | In progress |
| P1-A | Verification queue fairness and freshness | Replay same baseline inputs; separate first-time and stale recheck lanes, aging and expiry, explicit blocked/cap/time reasons; improve first-time and core attempts without increasing blocked requests or exceeding budgets; compare equivalent cohorts over actual runs | Planned |
| P1-B | Priority adapters | Start with one reproducible failure and dated public reference sample; preserve missing/blocked distinctions, negative identity fixtures; shadow vs current; promote one adapter at a time after evidence. Samsung/financial sources first, then GreetingHR, Toss, NAVER/Kakao as supported | Planned |
| P1-C | Role/identity normalization | Regression on Application Architect and other verified titles; separate role/seniority/employment/domain, strict ID/company/date and alias evidence; no unproven merges or inferred open/regular status; compare old/new classification counts and sample precision | Planned |
| P2-A | Source coverage and independent accuracy | Add verified official finance routes with tests and denominator notes; independent dated reference sets, precision/recall separately; blocked remains unknown; report missing source groups | Planned |
| P2-B | Storage and maintenance | Measure repo growth, bytes read, latency and operation reliability; retain history and backward-compatible exports; consider migration only with documented evidence, rollback and approval | Planned |

Operational goals remain on-time generation 100%, links >=95%, core attempts >=95%, core matched/eligible >=90%, no missed/duplicate known events. Overall recall requires an independent denominator; never relabel link coverage as recall.

## Checkpoint / how to resume

- P0-A verified. [PR #11](https://github.com/jongjoo/jobwatch/pull/11) passed [CI](https://github.com/jongjoo/jobwatch/actions/runs/50041085998) and merged at 86e562e. Deployment 50041335974 preserved the scheduled slots. Natural [run 50412512507](https://github.com/jongjoo/jobwatch/actions/runs/50412512507) passed tests, collection, projection and push. At d9a18fd2dbc1f0e6824527a6f96fdbcb0d702cfd rebuilding health matched every field and all three blob references. 17,636 vs 1,283,679 UTF-8 bytes across the three files (98.63% smaller, including the duplicated index). This verifies projection only. Collection was partial.
- P0-B baseline, 2026-12-12 through 18 KST. For all 14 expected slots, checked the scheduled report identity, successful collect/save steps and matching main push line. Excluded the 12/17 manual push. Generation and confirmed push each met the deadline 4/14 times (morning 2/7, evening 2/7). Nine first runner log timestamps already exceeded deadline. Median collection 407s, generation to push acknowledgement about 2.6s. All reports partial. The first runner log cannot distinguish scheduler lag from queue time.
- Run `python slot_timing.py YYYY-MM-DD morning data/report_morning.json` on a pinned report. Supply `--run-id` and only observed offset timestamps. Use `--runner-at` for the first runner line and `--pushed-at` for the successful main push matching that run's snapshot commit. Use `--nominal-at` only for an unambiguous cron occurrence and `--created-at` only from matching Actions metadata. Never infer either from a recovered slot. Missing evidence stays null. A JSON null input represents independently confirmed absence. Unreadable inputs must be investigated separately. Timing alone does not imply usable data.
- Next P0-B gate: bind actual Actions creation and start timestamps to run IDs and confirm a natural run's push. Compare trigger delay, queue time and collection separately. Preserve current cadence and duplicate guards. No extra dispatch. If an observation is unavailable record which field is missing and continue independent tests. Do not restart P0-A unless there is evidence of regression.
- Resume an open PR first. Use the checklist in #10 for the latest verified checkpoint and this table for the sequence. Reconcile a disagreement with pinned evidence once. Track CI, merge and production separately. Update this ledger only on substantive changes.
