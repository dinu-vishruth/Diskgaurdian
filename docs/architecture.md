# Architecture and engineering decisions

## Process layout

```mermaid
flowchart LR
  User --> UI[React dashboard]
  Tray[Windows tray] --> UI
  UI -->|session header| API[Loopback FastAPI]
  API --> G[Guardian job gate]
  Tray --> Controls[Capacity check and timers]
  Controls --> G
  Scheduler --> G
  G --> Monitor[psutil capacity sampler]
  G --> Scan[Bounded metadata scanner]
  Scan --> DB[(SQLite)]
  Monitor --> DB
  DB --> Stats[Deterministic history]
  Stats --> Forecast[Per-volume capacity forecast]
  Forecast --> UI
  Forecast -->|opt-in| Notice[Advance notice]
  G --> Agent[Bounded investigation]
  Stats --> Agent
  Agent -->|aggregate request| Provider[Offline / Ollama / Groq]
  Provider -->|diagnostic selections| Agent
  Agent --> Policy[Classification and planning]
  Policy --> UI
  G --> Approvals[Approval service]
  Approvals --> Policy
  Approvals -->|one exact grant| Executor[NTFS executor]
  Executor --> DB
  G -->|one-time review| Partial[Temporary file recovery]
  Partial -->|read-only original| Compare[Match existing bytes]
  Compare -->|explicit decision| Temp[Append and verify or discard partial]
  Temp --> DB
  G -->|opt-in only| Index[Rebuildable index maintenance]
  Index --> DB
  G -->|explicit review or scheduled rule| Maintenance[Wheel maintenance]
  Maintenance --> Evidence[Read-only pip evidence checks]
  Maintenance -->|validated handle only| Native[Windows file disposition]
  Maintenance --> DB
```

```mermaid
sequenceDiagram
  participant D as Dashboard
  participant A as Approval service
  participant S as SQLite
  participant W as Windows
  D->>A: Propose indexed identity and copy or move
  A->>W: Check both volumes, paths, policy and capacity
  A->>S: Record pending snapshot and destination
  D->>A: Confirm this exact operation ID
  A->>S: Consume grant and journal executing
  A->>W: Revalidate and open exclusive source and new temporary file
  A->>W: Copy, flush, compare length and SHA-256
  A->>W: Preserve times and commit without replacement
  A->>S: Record destination commit
  opt Explicit move after successful verification
    A->>W: Recheck source and mark exact handle for removal
  end
  A->>W: Confirm receipt and measure free space
  A->>S: Save result or fail closed
```

## State machine

The authoritative transition table is `backend/monitoring.py::EDGES`. Repeated samples allow self transitions. Errors may occur from any state. UNCONFIGURED can become HEALTHY or LOW_STORAGE only after validated configuration. A low sample opens a latched episode. HEALTHY, LOW_STORAGE, RECOVERED and AWAITING_APPROVAL can enter INVESTIGATING. A scan returns to a measured state or awaits review. Authorized index and pip maintenance can enter EXECUTING from investigation. Personal transfers require AWAITING_APPROVAL. Forecasts have no state transition or execution authority. EXECUTING proceeds to VERIFYING or ERROR. Verification returns to a sampled state. ERROR permits resampling and investigation without replay. The persisted low flag remains independent of approval and activity indicators.

The scheduler uses one process lock per data directory and one work gate. Reads of dashboard snapshots remain available while a worker scans. A stop signal cancels traversal between entries. The app handles missed intervals with a fresh capacity sample. Each configured volume is bound by drive letter and volume identity. A reused drive letter fails closed.

## Measurement and storage

See [SQL DDL](../backend/schema.sql). SQLite uses WAL, full synchronization and explicit writer transactions. Time fields are Unix seconds. File times use nanoseconds encoded as strings on the wire. Sizes are integer bytes.

| Relation | Role |
|---|---|
| kv | Validated preferences, protected credential, per-volume monitor and early warning state, scan queue and timestamp |
| samples | Capacity measurements by volume and time |
| reports | Bounded investigation summaries, coverage, categories, application hints, growth and evidence IDs |
| folder_samples | Latest comparable direct file totals by fully enumerated folder |
| file_index | Rebuildable searchable metadata by volume and file ID. The cycle, parent and extension columns support bounded updates, direct folder refresh and duplicate grouping. |
| transfer_journal | Per-operation checkpoint, timestamp, private temporary path, destination file identity and local SHA-256 fingerprint. Removed with its proposal. |
| proposals | Exact action input, original status, verified destination receipt, recovery metrics and optional partial_recovery receipt |
| events | Chronological structured decisions and trace IDs |
| usage | UTC monthly cloud reservations and reported tokens |
| cache_rules | Individually authorized pip paths, volume and cache identities, private SHA-256 fingerprints, minimum age and suspension flag |
| cache_receipts | Attempt ID, time, volume, authoritative status and JSON outcome with logical bytes and free-space readings |
| notes | User-authored memory with explicit edit and delete |
| searches | ID, timestamp, monitored volume identity, user-entered title and validated diagnostic criteria. Subject to history retention. |

Version 0.2 adds a [deterministic planner and inspection path](recovery.md). Pending creations share one SQLite transaction and log only after commit. The operation journal commits each checkpoint independently of the following filesystem step so that the next process can report an interrupted decision without replay. The database and filesystem have no shared atomic commit.

The scanner incrementally enumerates a queue of local directories, prioritizing common personal folders. It budgets entries, elapsed time, entry rate, depth and queue size. It uses no content hashes until a transfer. Interrupted directory position uses an enumeration offset. A changing directory can cause missed or repeated entries. It is a sample, not an NTFS journal. Folder comparison excludes interrupted or inaccessible direct listings. Only non-continuation passes without a remaining queue compare category and app totals. Coverage changes can still distort estimates. A cache category increasing on consecutive comparable reports is a recurrence hint.

For an hour, day, week and rolling 30-day window, the nearest comparable sample within 15% of the window is used if the elapsed span covers at least 80%. Net growth is first free bytes minus latest free bytes over elapsed days at the same total capacity. At least three observations over a day are required. [Decision 15](forecast.md) describes the separate daily trend, projected trigger, exhaustion estimate, retrospective checks and optional warnings. An unusual increase requires six usable rate intervals and exceeds the maximum of zero, triple the prior median and the prior median plus six median absolute deviations. These statistics never authorize changes.

## Decision records

1. **One local Python process.** A browser and static React bundle avoid a separate desktop runtime. A single gate keeps decisions serial and simplifies recovery. Long transfers can delay monitoring or chat.
2. **SQLite and structured diagnostics.** Keep exact decisions, timestamps and supporting observations. Use bounded lookups and local matching. No semantic store or model reasoning log. Resetting history also removes restore evidence.
3. **User-mode scheduling.** Use a thread, [per-user logon startup](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys) and a native [notification icon](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/ns-shellapi-notifyicondataw). No elevated service or scheduled task is required. The user must be logged in.
4. **Bounded AI.** Both inference protocols share a selection contract. The model can request additional evidence from a catalog. Only the application renders conclusions and file actions. This limits conversational flexibility and protects untrusted metadata.
5. **Fail closed on unsupported transfers.** Require local NTFS, one data stream, one link, explicit approval and exclusive handles. Ordinary user permissions and the owning application's supported tools take precedence over generic cleanup. [Decision 14](cleanup.md) explains the narrow exception for individually reviewed pip wheels.

Version 0.3 adds [application evidence, index updates and local comparisons](scanner.md). One SQLite transaction commits the folder baselines, report, index changes and continuation. The comparison service shares the job gate and reads both files only through validated Windows handles. It has no execution permissions and is outside the model tool catalog.

Version 0.4 adds [drive-bound conversation context and saved diagnostic searches](assistant.md). The dialog service resolves references and supplies current evidence to the investigation engine. Provider responses can select additional validated tools. The same job gate serializes chat, provider tests and execution. An inference timeout can delay background checks.

Version 0.8 adds a [folder explorer and local folder conversations](folders.md). A report reference resolves through the bounded SQLite file index. Browse and chat share the same path boundary and use existing policy labels. A new scan report expires the reference.

Version 0.9 adds [shared tray and dashboard controls](background.md). Timers are local scheduling preferences, independent of cleanup policies. Alert history reuses the SQLite event log and per-drive cooldowns. Read acknowledgement is independent of approvals.

Version 0.10 adds a [release verification process](release.md) and request validation before API dispatch. Each SQLite store reuses sample range calculations and chart points for up to 26 volumes. The key includes the latest eligible timestamp and capacity, connection change count and SQLite data version. Writes invalidate cached results conservatively. Transactions bypass reuse and pruning drops cached series. Daily anchors, rolling time windows and forecasts are recalculated using the current time, trigger and available bytes. Callers receive copies of chart rows.
