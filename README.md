# DiskGuardian AI

A local Windows storage investigator with a React dashboard, SQLite history, bounded diagnostic tools and individually reviewed NTFS transfers. The app works offline. You supply every drive’s trigger and recovery target.

**Release status — 0.10.0 preview for Windows x64.** This build exercises native file operations. Back up important data and start with a synthetic copy. The [validation record](docs/validation.md) identifies outstanding desktop, hardware and model tests.

## New in 0.10.0

The [Windows release process](docs/release.md) checks source inputs, package file integrity, dependency versions, and the extracted application. The preview reports differences from the Python lockfile. Run **Verify installation.cmd** inside a trusted extracted copy to check for changed files. Local API requests now require unambiguous JSON objects. Repeated dashboard refreshes reuse the sampled history chart and still calculate forecasts with current free space.

## Background controls introduced in 0.9.0

Open the [background monitoring panel](docs/background.md) from the status button or bell. Record a capacity-only check, see the next deadline, pause automatic investigations and maintenance, or mute alerts separately. The tray menu offers one-hour pauses. The notification inbox shows recorded evidence and Windows submission status.

## Folder exploration introduced in 0.8.0

The [interactive folder map](docs/folders.md) shows which subfolders account for the most indexed bytes. Browse direct files or include descendants, sort by modification time, and choose **Ask about this folder** for local questions and follow-ups. Folder mode works offline, even when a model is configured.

## Interrupted transfers introduced in 0.7.0

[Interrupted transfer recovery](docs/partials.md) lets you compare a recorded temporary file with its original. In **History → Inspect transfer**, choose whether to finish a verified copy, discard only the matching temporary file or leave both untouched. Each action requires a fresh review. The source is always retained. **Discard permanently removes the temporary file and bypasses the Recycle Bin.**

## Forecasts introduced in 0.6.0

[Capacity forecasts](docs/forecast.md) estimate when a drive will reach your trigger and when it might fill. Overview shows a range of scenarios, recent prediction errors and a calculator for one-time changes. Ask the assistant when you might run out of space. These estimates work offline with capacity samples alone.

Early warnings are off by default. Configure each drive separately in **Settings → Free space**. A forecast can only notify you. Actual measurements still determine low-storage investigations.

## Cleanup introduced in 0.5.0

[Cleanup](docs/cleanup.md) lets you inspect supported pip wheel cache entries locally, then choose whether to remove one file now or allow a scheduled low-storage rule for that exact artifact. Both require explicit confirmation. **Removal is permanent and bypasses the Recycle Bin.** History separates verified logical bytes removed from the change in free space.

## Investigation assistant introduced in 0.4.0

The [investigation assistant](docs/assistant.md) follows references to earlier results, explains which checks produced its answer and links to a review screen. Save a diagnostic search locally to run it again against fresh evidence. Raw questions stay out of SQLite. Follow-ups expire when the underlying report or settings change.

The [model guide](docs/providers.md) explains how to test the saved Ollama or Groq model with a synthetic diagnostic. The assistant reports provider issues, request counts, token use and estimated cloud reservations. Offline operation remains the default.

## Scanner features introduced in 0.3.0

The [intelligent scanner](docs/scanner.md) tracks new, changed and unchanged file metadata across bounded passes. Storage explorer now shows app-specific category totals, lets you refresh a single folder and offers a local, read-only comparison of two explicitly selected duplicate candidates. The assistant can report candidate groups but cannot request file reads. Run a fresh investigation after upgrading.

## Recovery features introduced in 0.2.0

**Recovery planner** compares the configured target with current free space, accounts for pending destination writes and suggests a small set of eligible moves. You can change the selection. Sending it to Approvals only creates pending proposals. A separate review lists every exact path and requires explicit confirmation before any source removal.

**Transfer recovery** adds phase progress, cancellation before finalization and read-only inspection of interrupted operations. Check destination contents against the locally recorded transfer fingerprint only when you choose to. No interrupted move is replayed.

See [the recovery workflow](docs/recovery.md) for planning, limits, cancellation, upgrade and troubleshooting.

## Start from the portable build

1. [Check the archive checksum](docs/release.md) against a trusted copy. Extract all of `dist/DiskGuardian-AI-Windows-x64.zip` to a short, private local path, for example a directory under your Windows user profile. Keep the runtime and UI together.
2. Run **Verify installation.cmd** and confirm success. Open **DiskGuardian AI.cmd** as a normal user. **Console.cmd** displays startup diagnostics. No separate Python, Node, model server or administrator rights are needed for the packaged build.
3. Choose drives. Set a trigger and a larger recovery target per drive. Review scheduling, protection, automatic index maintenance and privacy. Use **Preview dashboard** to defer setup.
4. Select **Run investigation** for a bounded metadata pass. Open **Storage explorer** for individual files or **Recovery planner** for a target-based selection. **Approvals** is the only dashboard route to execute personal file transfers.
5. Close the tab to leave the local process running. Reopen the launcher or click the tray icon to return. **Quit application** stops the process.

The portable build is unsigned. The dashboard launches at a random loopback port. Avoid sharing the launch URL or profile. No account, subscription or cloud key is required.

## Start from source

Use Windows x64, a standard CPython 3.14 installation, uv and Node.js 22 or 24 with npm. The project targets Python 3.12 and later. Packaging was exercised with the standard 3.14 Windows distribution. This portable preview used the previous release’s runtime dependencies. The source lock resolves newer versions. See [validation](docs/validation.md).

```powershell
uv sync --locked
Set-Location frontend
npm.cmd install
npm.cmd run build
npm.cmd test
Set-Location ..
uv run python -m pytest
uv run python -m scripts.evaluate
uv run python -m scripts.smoke
uv run python -I launch.py
```

After dependencies and assets are built, run `.\.venv\Scripts\python.exe -I launch.py` to launch without resolving packages. Use `--data-dir .local\preview` for a separate local profile. Startup registration and pip maintenance are unavailable on custom profiles. Do not configure real drives when testing transfers. Run the automated fixtures instead.

## Capabilities and limits

- Local fixed and removable drive letters, independent GB or percentage limits, hysteresis, time series, configurable checks, scheduled investigations, battery controls and notifications.
- Incremental metadata sampling, category and app hints, folder deltas, opt-in duplicate comparisons and deterministic threshold forecasts. Results explicitly report partial coverage.
- An offline assistant plus optional Ollama and consented Groq diagnostic planning. Model output is limited to validated tool selections. Chat cannot grant or execute approvals.
- Target-based recovery planning, destination reservations and one-time batch review.
- Independent opt-in permissions for DiskGuardian's rebuildable metadata index and individual pip wheels. All other third-party caches remain investigation-only. There is no general delete operation.
- Copy and move are distinct decisions. Moves require a successful verified copy before original removal. A return move requires a separate approval. Naming conflicts, alternate streams and unsafe paths block transfers.

## Documentation

- [Scanner, comparison and upgrade guide](docs/scanner.md)
- [User manual and recovery](docs/manual.md)
- [Ollama and Groq configuration](docs/providers.md)
- [Architecture, data flow and engineering decisions](docs/architecture.md)
- [MVP, milestones and initial testing plan](docs/plan.md)
- [Database DDL](backend/schema.sql) and [API guide](docs/api.md)
- [Security, privacy and review boundaries](docs/security.md)
- [Illustrative reports](docs/examples.md)
- [Validation, benchmarks and packaging](docs/validation.md)
