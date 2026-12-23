# Investigation assistant

## Upgrade

Finish any pending transfers and reviews. Disable **Start with Windows** before moving the installation. Quit the application, back up the closed user profile and extract the complete portable package into a new private directory. Start **DiskGuardian AI.cmd** as a normal user. Recheck your monitored volumes, settings and startup preference. This release adds the SQLite searches table when the application opens. It does not enable cloud access, change cleanup permissions or start a model on launch.

## Ask a question

Select a monitored drive. Ask “When will I run out of space?” for a [local capacity forecast](forecast.md) without inference or a file scan. Run an investigation for file-related questions. Open **AI assistant**. The assistant uses the available index, recent reports, stored review decisions and live free-space measurements. Asking a question never reads file contents or starts a filesystem scan.

| Start with | Then ask | What to check |
|---|---|---|
| Show the top 3 largest videos | Is the second one protected? | The second displayed file and its current policy |
| Show the largest files | Only videos | A refreshed ranking with the video filter |
| Find duplicate videos | Can I move those? | Candidates from the displayed group rows that still qualify for review |
| Which app uses the most storage? | How big is its cache? | Cache categories attributed to the highest ranked app |
| What grew this week? | What about last month? | A comparable time window or an explicit lack of evidence |
| Show transfer history | Show rejected recommendations | Retained review counts and verified logical bytes on that source drive |

For example, suppose a synthetic investigation lists three recordings. The second recording is protected. Asking whether that one can move will show no eligible moves for that selection. Asking about all three can suggest reviewing the other two. Opening **Recovery planner** begins an independent review. No chat answer grants permission, queues proposals or preselects files.

Use **Start a new topic** to avoid referring to the last answer. A drive change shows that volume's conversation. After a new report or a settings edit, ask a fresh question. A stale reference may also occur after a restart or memory expiry. **Clear chat** clears this tab's transcript for all drives and invalidates references in the application process. Other tabs can still display earlier replies until closed.

## Read the answer

The evidence panels name the tool, type of evidence and elapsed time. **Requested** identifies a diagnostic chosen by the question matcher. **Follow-up check** identifies an additional check selected from earlier observations. **Model selected** identifies an optional diagnostic selected by the configured provider. Expand the panels to see the measurements. Each recommendation identifies its supporting tool and opens an existing screen.

Logical lengths differ from physical space recovered. Application names are hypotheses from paths. Duplicate candidates share metadata. A move estimate excludes protected and unknown items, but further checks at proposal and execution time can disqualify an item. A positive net change in the history panel indicates storage consumed. Folder changes compare available folder samples and may span another period.

## Reuse a search

1. Choose **Save search** on a general result and enter a short private label. Results referring to a particular file selection or app cannot be saved.
2. Expand **Saved searches** to inspect the intent, optional period, video filter and row limit. Choose **Run** to evaluate them again against current evidence. Replaying a search uses the current model settings and may incur charges when Groq is enabled.
3. Use **Rename** or **Delete** to manage an entry. To change its criteria, run a new question and save the new search. Saved searches are local to the original volume. Up to 100 are retained across all drives, subject to history pruning.
4. **History → Clear local history** clears all saved searches, reports and conversation references. Review its warning first. It also removes pending reviews and transfer receipts.

Only explicit saves create reusable searches. The application stores no raw questions, transcript or tool output in the search record. A label is user-entered text stored locally and never interpreted as instructions. Avoid including personal details or secrets. Approval decisions continue to follow their existing scope and retention.

## Decision record 13 · Bounded context and model-assisted planning

```mermaid
flowchart TD
    A[Question or saved criteria] --> B[Resolve drive and report]
    T[Previous answer ID] --> B
    B --> C[Required diagnostics]
    C --> D[Additional local checks]
    D --> E{Model configured and within limits?}
    E -->|Yes| F[Fixed intent and aggregate observations]
    F --> G[Validate requested diagnostics]
    G -->|New authorized check| D
    G -->|Invalid or repeated| H[Compose answer from evidence]
    E -->|No| H
    H --> I[Short-lived context]
    H --> J[Optional saved search]
    H --> K[User opens separate review screen]
```

The dashboard retains up to 20 messages. The local backend keeps at most 64 turn references with a 30-minute lifetime. A reference binds to the volume, last report and settings revision. It contains resolved criteria and displayed file IDs or an inferred application label when applicable. The backend retrieves indexed metadata again and reevaluates permissions. A saved search has no authority to select a filesystem path, run an executable or open a content stream.

English patterns recognize a limited set of follow-ups, including ordinals through fifth. The default file sample is the largest 250 indexed files and the per-tool display limit is 1–20. The scope of a file follow-up comes from the first populated file evidence list. App-specific file rankings use that app's indexed entries. Ask for an explicit file list if a reference is ambiguous. Chat cannot certify current file identity or prove that an indexed path still exists.

The provider receives predefined intent labels, diagnostic names, row counts and a few numeric byte totals. The application discards model prose, validates each plan before dispatch and composes its own response from the results. Iterations, distinct tools, time, input and output allowance, retries and monthly cloud reservations are bounded. Repeated tools stop adding work. Failure leaves local evidence available. See [model setup and testing](providers.md), [API contracts](api.md) and [validation](validation.md).
