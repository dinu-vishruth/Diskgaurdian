# Delivery plan

## Requirements and architecture review

A threshold is a user preference. A drive letter can be reassigned. Bind each watch to its local volume identity, compare integer bytes with an inclusive low watermark, latch until the higher target and persist that latch across restarts. An unconfigured installation has a capacity preview and no background or mutation authority. A threshold starts an inquiry. It confers no execution rights.

The MVP is a single-user Windows process, a loopback dashboard, a setup wizard, scheduled capacity samples, bounded manual and low-space metadata investigations and an explanation of observed changes. A useful offline result with no model, no fabricated historical data and no implicit cleanup is the first release gate. Add richer features behind independently testable boundaries.

## Decisions

1. Use CPython, uv, FastAPI, Pydantic, psutil, SQLite and a bundled React/TypeScript UI. Keep one owner process and a single writer for decisions. Native Windows APIs handle file sharing and user-bound secrets. A browser keeps distribution smaller than a second browser runtime. esbuild is enough for the static UI.
2. Use a small in-process scheduler with optional logon startup. No admin service, continuous volume crawler, arbitrary shell or remote management. Bound metadata work and report coverage. Do not infer deleted files from a partial crawl.
3. Use normalized time series with bounded JSON reports and a rebuildable file index. Never save file contents or raw chat. Prefer transparent window statistics to embeddings. No vector store.
4. Constrain optional model output to selections from a tool catalog and evidence IDs. The application constructs all user-facing facts and action parameters. Send only controlled categories and numbers to cloud models with consent. There is no cloud fallback.
5. Default deny. Offer transfer only for recognized personal files. Use exclusive handles, no-clobber commit, verification and a distinct removal authorization. Limit unattended maintenance to separately approved index cleanup and exact pip wheel rules. Require a verified outcome for each operation.

## Test strategy and gates

Use fake capacities, a controllable clock, disposable SQLite databases, synthetic trees, injected provider responses and fault injection. All execution tests use fixtures in a temporary directory. Any unauthorized mutation fails the suite. Test isolation and safe failure before happy paths. Verify boundaries at the API as well as the service. Measure the synthetic scan and evaluation workloads separately from production observations. Exercise the dashboard with preview data and an isolated temporary profile.

| Gate | Required evidence |
| --- | --- |
| 1 | Validation, independent volumes, exact threshold, restart and hysteresis tests |
| 2 | Capped traversal, cancellation, cloud, links and permissions |
| 3 | Retention, persisted trends and sparse-data uncertainty |
| 4 | Schema errors, budgets, redaction, offline behavior and bounded tools |
| 5 | Grounded intent and evidence selection, explicit policy outcomes |
| 6 | Rejection, protection, one-time grants and stale identity |
| 7 | Exclusive access, failed verification, interrupted transfer and opt-in cleanup |
| 8 | Type check, production build, API authorization and interactive review |
| 9 | Process exclusion, scheduler, startup and notifications |
| 10 | Regression suite, benchmark, privacy review and portable package smoke test |
| 11 · 0.2 | Plan to a user-defined target, confirm exact moves, cancel before commit, and inspect interrupted transfers without replay. See [implementation and trade-offs](recovery.md) and [acceptance results](validation.md). |
| 12 · 0.3 | Attribute applications, refresh the metadata index incrementally, and compare two eligible files only with consent. See [scanner design and acceptance](scanner.md). |
| 13 · 0.4 | Resolve bounded follow-ups, rerun user-saved searches and verify provider contracts. See [assistant design](assistant.md) and [test evidence](validation.md). |
| 14 · 0.5 | Inspect supported pip cache entries with consent, bind approvals to an exact artifact, suspend interrupted rules and verify removal separately from free space. See [cleanup design](cleanup.md) and [validation](validation.md). |
| 15 · 0.6 | Project the configured trigger and full drive separately, check uncertainty against held-out samples, and allow opt-in advance warnings without scan or execution authority. See [forecast design](forecast.md) and [validation](validation.md). |
| 16 · 0.7 | Require an explicit comparison and new approval for finishing or discarding an interrupted temporary copy. Verify preservation of the original, separate receipts and no replay. See [recovery design](partials.md) and [test results](validation.md). |
| 17 · 0.8 | Navigate indexed folder totals, filter direct or nested files, and ask local questions bound to the current report. See [design and trade-offs](folders.md) and [validation](validation.md). |
| 18 · 0.9 | Track scheduled checks, pause automatic scans independently of alerts, review local notices and control monitoring from the tray. See [background design](background.md) and [validation](validation.md). |
| 19 · 0.10 | Integrate release gates, verify source and installed files, bound API inputs and measure repeated history reads. See [distribution decisions](release.md) and [validation](validation.md). |
