# Validation and packaging

## Reproduction on Windows

Use a non-administrator test account and synthetic fixture trees. Run from the project root after the [source setup](../README.md).

```powershell
uv run python -m pytest
uv run python -m scripts.evaluate
Set-Location frontend
npm.cmd run build
npm.cmd test
Set-Location ..
uv run python -m scripts.smoke
uv run --locked python -m scripts.release
```

See the [release guide](release.md) for the strict build, explicit preview option and installation check. The release command repeats the frontend and backend gates, refreshes OpenAPI, creates both archives and checks their integrity. It stages and extracts the portable app in fresh temporary directories. The app smoke test uses an unconfigured profile. A separate synthetic transfer test runs with the staged and extracted Python runtimes.

The package builder expects the standard Windows x64 CPython layout with pythonw.exe, Lib and DLLs. Use a clean local installation and environment. It stages interpreter binaries, selected standard libraries, allowlisted installed distributions with their metadata, third-party license notices, the application, built UI and documentation. It runs the smoke test against the staged runtime before creating the ZIP. No signing, publishing, registry changes or automatic installation occur. Check distribution licenses and sign the release before distribution.

Windows denied access to packages in the changed project environment during the 0.7 and 0.8 runs. The 0.9 and 0.10 runs reused the isolated environment. The 0.10 download attempt failed with Windows socket error 10013. Eleven installed runtime versions differ from the project lock. See build-info.json for the exact pairs. The full test suite and portable preview used an isolated CPython 3.14 environment with runtime distributions from the checksum-verified 0.6.0 Windows archive and locally available pytest 9.1.1 tooling. See versions.txt in the portable archive. The workspace uv.lock passed an offline consistency check and is included in the source archive. Network restrictions prevented installation and validation of those newer versions. The npm lock was reconstructed from staged modules. Verify package provenance, run the locked suite and rebuild in a clean connected environment before distributing externally.

## Acceptance matrix

| Stage | Implemented design and gate | Test evidence | Limits |
|---|---|---|---|
| 1 | Settings and capacity sampler. Independent per-volume limits, inclusive trigger, persisted latch and no default thresholds | test_monitor, test_api | Drive-letter volumes only |
| 2 | Read-only, cancellable bounded metadata traversal. Report incomplete coverage and suppress hard-link double counting | test_scanner, test_safety | No block allocation or USN journal |
| 3 | SQLite measurements, comparable folder totals, trend windows, retention and restart recovery | test_history, test_safety | Sampling can miss changes between passes |
| 4 | Optional provider adapter, typed diagnostic selection, token and rate controls | test_agent, test_safety | Synthetic HTTP and adapter fixtures. Live model compatibility remains unverified. |
| 5 | Local evidence templates, bounded iteration and deterministic review candidates | test_agent, scripts.evaluate | English intent and bounded references |
| 6 | Immutable proposals, explicit decisions, suppression and protected paths | test_executor, test_safety | Shared grant lifetime of 24 hours |
| 7 | Exclusive NTFS transfers and opt-in regenerable index maintenance | test_api, test_executor, test_safety | Only local NTFS for transfers. Only the dedicated pip integration supports external cache removal. |
| 8 | Strict TypeScript build and rendered setup, overview, explorer, planner, assistant, approval and history views | frontend/tests/render.tsx, test_api | Browser interaction and visual layout still need review |
| 9 | Background thread, battery and notification checks, per-profile process lock, optional user startup and tray | test_api, scripts.smoke | Windows logon, sleep and shell notification delivery require a desktop test |
| 10 | Loopback protection, security review, performance sample, staged portable bundle | test_api, test_safety, scripts.evaluate, scripts.package | Unsigned build. No external security audit or independent OS matrix. |
| 11 | Target matching against exhaustive search, capacity reservations, selection rollback, final approval, cancellation, four process exit boundaries and opt-in integrity checks | test_planner, test_recovery, frontend/tests/render.tsx, scripts.transfer_smoke | Best fit limited to displayed candidates. Process exit tests do not simulate physical media failure. |
| 12 · v0.3 | Path attribution, per-cycle index updates, restart, folder refresh, duplicate comparisons and cancellation | test_intelligence, frontend/tests/render.tsx, scripts.transfer_smoke | App names remain inferred. Comparisons cover supported local NTFS pairs. |
| 13 · v0.4 | Drive-bound follow-ups, editable saved searches, provider plan validation and local fallback | test_dialog, frontend/tests/render.tsx, scripts.transfer_smoke | Synthetic responses. Live accounts and interactive browser behavior require validation. |
| 14 · v0.5 | Consent, exact pip evidence, revalidation, recurring permission, restart suspension and verified logical outcomes | test_maintenance, frontend/tests/render.tsx, scripts.cache_smoke | Synthetic wheels on local NTFS. Browser interaction and real-world cache diversity remain untested. |
| 15 · v0.6 | Volume-specific robust forecasts, evidence checks, warnings, offline assistant and calculator | test_forecast, frontend/tests/render.tsx, scripts.evaluate, scripts.transfer_smoke | Synthetic time series. Real-world accuracy, interactive rendering and Windows notification delivery require field testing. |
| 16 · v0.7 | Journal-bound temporary recovery, explicit comparison, copy completion, discard, failure handling and restart receipts | test_partials, test_recovery, frontend/tests/render.tsx, scripts.transfer_smoke | Synthetic roots on one NTFS volume. Distinct physical drives and interactive controls require desktop validation. |
| 17 · v0.8 | Folder totals, growth, paging, exact selection, authenticated queries and local follow-ups | test_folders, frontend/tests/render.tsx, scripts.transfer_smoke | Indexed files only. Interactive layout and keyboard testing remain open. |
| 18 · v0.9 | Persistent timers, daily deadlines, capacity-only check, battery deferral, volume isolation, alert acknowledgement and native message handling | test_background, frontend/tests/render.tsx, scripts.smoke, scripts.transfer_smoke | Simulated shell and power events. Real logon, tray interaction and Windows delivery require desktop testing. |
| 19 · v0.10 | Strict JSON, session and response checks, bounded history reuse, package inventory, installation verification and extracted smoke | test_hardening, test_release, scripts.evaluate, scripts.release | Unsigned preview with explicit dependency differences. Desktop and hardware checks remain open. |

## Observed results

The 0.9 baseline of 293 backend tests was extended with 48 checks for 0.10. The tests run with Python 3.14.3 on the Windows development host. The test client emitted a Starlette HTTPX deprecation warning. The React static render suite and production TypeScript build passed. The package smoke test used an isolated profile, loopback HTTP and no tray. It checked the bundled assets, missing-session rejection, unconfigured mode, duplicate-launch exclusion and clean shutdown.

One offline 0.10 run on 1,003 small synthetic files measured 0.3232 seconds of traversal, 557,527 peak traced Python bytes during traversal, a 3,375,104-byte process RSS increase across the file evaluation and 41.037 ms mean offline investigation time. The expected tool appeared for 10 of 10 fixed prompts. All 5 restricted tool names were blocked. Before-and-after fixture contents showed zero unauthorized changes. The top 250 entries included 247 expected review candidates and three exclusions. No personal cleanup proposals were produced. A separately approved 1,099-byte move had zero logical-size error. Cloud spend was zero. These are small fixture measurements. They do not predict whole-drive performance, LLM accuracy or physical space recovery.

## Release and history checks

On 150,000 synthetic samples the initial calculation took 97.13 ms and ten repeated reads had a median of 5.253 ms. All repeated results matched the initial calculation. The release report contains separate measurements for its own run. The suite checks fresh forecasts, chart isolation, resize, deletion, rollback, cross-connection changes and the cache bound. These timings vary by machine.

HTTP tests check repeated fields, ambiguous headers, non-finite numbers, encoding, depth, size, empty commands and strict settings without touching personal data. Distribution checks cover archive entry paths, duplicate names, links, extra files and changed or missing installation contents. A staging check verified installed package records. No external security audit was performed.

## Background monitoring checks

The 26 new cases include restart persistence, independent timers, authentication, scheduling, battery and drive changes, bounded unread state, history erasure and failed shell requests. A hidden Windows message window received simulated resume and taskbar restart messages with the shell API stubbed. Native menu construction used a simulated choice. No visible tray icon, registry modification or real sleep cycle was required. The React suite covered the panel, paused states and alert rendering. The in-app browser was unavailable. The portable checks cover preview restrictions and a capacity-only observation in manual mode on synthetic drives.

## Folder navigation checks

Synthetic metadata tests cover similarly named siblings, literal percent and underscore characters, empty and stale indexes, missing files, direct growth, pagination, context changes and refusal to save folder searches. A provider configured for local inference was prevented from making any calls. Render checks exercise proportional tile areas, zero sizes, overlap, escaped labels, disabled paging and stale chat. The in-app browser was unavailable for live interaction.

## Partial recovery checks

Forty additional cases cover read consent, incorrect or expired IDs, changed bytes with restored timestamps, locks, hard links, streams, protected paths, headroom, unexpected destination creation, failed verification, cancellation, disconnection and interrupted receipts. Two existing subprocess tests now recover a two-byte partial and a fully written temporary file after process exit. They confirm that recovery finishes as a copy and keeps the original.

React checks exercise default permissions, blocked actions, escaped paths, expiry and separate receipts. Interactive browser testing was unavailable. The packaged transfer smoke test also verifies completion and discard of two separate synthetic 30,000-byte partials. No personal files are used.

## Forecast checks

The 29 new backend cases cover irregular sampling, outliers, missing periods, stale data, sudden rate changes, resized drives, restart, threshold equality, GB and percentage watches, quiet hours, notification cooldowns, permissions and offline saved searches. The synthetic benchmark inserted 150,000 readings one minute apart. The history query and estimate took 65.29 ms in the 0.9 run, produced 240 chart points and returned exactly 50 days on the constant-rate fixture. The timer excludes inserts. This measures arithmetic and query cost on one host. Real workloads may change direction without warning.

Rendering tests covered unavailable estimates, projection labels, warning fields, scenario capacity checks and both change directions. Interactive testing was unavailable in the in-app browser. The portable transfer smoke fixture also checks a known daily decline and an offline forecast question before scanning files.

## Cache maintenance checks

The 52 new backend cases cover local read permission, one-time approvals, rule scope, age, cooldown, cancellation, stale files, locks, tampering, exclusions, interrupted writes and receipt semantics. React rendering tests exercise permission defaults, rule controls and signed free-space changes. Interactive browser testing was unavailable.

Pip 25.3 listed both same-name wheels in separate synthetic cache shards using `pip cache list demo --format=abspath` with a disposable cache. The isolated cleanup smoke test removes just the approved wheel, checks the other copy and source record and verifies the logical result with zero simulated change in free space. Run it from the extracted Windows package with `.\runtime\python.exe -I -B scripts\cache_smoke.py`. The script creates its own temporary fixtures and database. It takes no cache path.

## Assistant workflow checks

The 27 new cases cover follow-up scope, rank selection, app drill-down, previous outcomes, invalidation on drive, report or settings changes, saved search replay after reopening SQLite, deletion and expiry. A synthetic HTTP service on a loopback port exercised local discovery and inference framing. Mock transports covered tool calls over multiple rounds, structured output fallback, malformed plans, invalid credentials, rate limiting, timeouts and cloud data minimization. An explicit model test did not execute the selected tool. The packaged smoke test checks an offline file list, a scoped follow-up and replay of a saved search with synthetic files. The local Ollama discovery check found no reachable server. No Groq requests were sent to the live service. Interactive browser testing was unavailable.

## Scanner workflow checks

The 38 new cases include legacy database migration, attribution examples, a restart between index passes, duplicates split across passes, changes to a directory during continuation, a failed folder refresh, late cancellation with transaction rollback, and an actual cancellation request while two Windows files were open. Equal-size files with identical modification dates and different bytes were distinguished. A difference in the final block was detected. Protected paths, locks, alternate streams, replaced volumes, invalid consent and stale reports did not produce a successful comparison. Dashboard tests cover escaped path text, restrictions on candidate selection and distinct outcomes. The in-app browser was unavailable for interactive checks.

## Recovery workflow checks

The optimizer matched exhaustive search on 200 seeded small problems. Stale approvals, changed files, repeated selection IDs, destination changes, insufficient cumulative space and conflicts were rejected. A failed batch left no partial proposals or phantom log entries. Cancellation was exercised during copying, both integrity phases and a concurrent HTTP request. Late cancellation was denied. Child processes exited during a partial copy, after copy verification, after destination commit and after the original handle closed. The next process recognized interruption in all four cases. Inspection left available files intact. A same-length content change with the original modification time restored failed both re-verification and a return transfer.

The automated transfer test uses two isolated roots on one NTFS volume. To repeat on distinct disposable volumes, use two existing, private, writable local NTFS test directories. The following example uses PowerShell from the extracted package.

```powershell
.\runtime\python.exe -I -B scripts\transfer_smoke.py --source-parent C:\TransferLab --destination-parent D:\TransferLab
```

The test rejects same-volume parent arguments. It creates temporary directories, uses synthetic capacities and an isolated database, generates a 1 MiB file, runs a reviewed move, verifies its contents and approves a separate return. It also compares a synthetic twin and refreshes the containing folder. Only generated fixture files are used.

## Remaining release checks

Use clean Windows 10 and 11 VMs, disposable local NTFS volumes and synthetic fixtures. Check scaling, keyboard navigation and high contrast in the browser, tab reopen, tray clicks, quiet hours, logon startup and resume. Exercise distinct-volume moves, safe unplug simulations and abrupt termination at the copy, rename and journal boundaries. Confirm no silent replay and inspect both locations. Run the model smoke checks against a local server and an explicitly consented test cloud account with billing caps. Verify long-duration index size and cleanup effectiveness before expanding policy scope.
