# Exploring folders and asking local questions · v0.8.0

## Walkthrough

1. Choose a configured drive and run an investigation. In **Storage explorer → Folders**, the area of each tile represents logical bytes from the current scan cycle. The adjacent list also shows folders with zero-byte files. Every visible folder can be opened from the list.
2. Choose a folder and use the path above the map to go back up. **Files here** selects direct files only. **Include subfolders** restores the whole subtree. Search further within that selection, narrow by category, or sort by size or modification time. Changing folder clears file filters and selection.
3. **Ask about this folder** includes its descendants even if the file list was filtered. Ask “Show the largest folders”, “What grew here?”, “Show the oldest modified files” or “Which app uses the most storage?”. After a file list, ask “Is the second one protected?” or “Can I move those?”.
4. **View folder** returns to that selection. **Exit folder mode** returns to questions about the drive, including forecasts, duplicate candidates, and transfer history. A report change expires the selection. Select the folder again to use the new evidence.

No approval, file transfer, deletion, or saved search is created by a folder question. A possible move still needs a separate review of the exact proposal.

## Reading the numbers

The map partitions each indexed identity into one direct file or one child subtree. It shows up to eight children from the current page separately. Other folders groups the remainder across all pages. Folders and files are paged independently in groups of 50. A missing directory may contain no indexed files. The map omits empty directories. A partial pass, inaccessible entries, changed files, hard links, and the 50,000-row index limit can all affect totals. Metadata can be stale. Allocated space can differ from logical file size.

Growth is a separate measurement. Only increases in files directly inside a completely enumerated directory are compared with the previous comparable observation. The latest report retains up to 24 such increases across the drive. A missing value does not establish zero growth. The comparison interval can differ from the time window in a question. App associations are hypotheses. Video filtering and date ordering occur before the 250-file assistant sample. Move suggestions use that bounded sample, apply existing classifications and skip suppressed suggestions.

For example, in a synthetic folder with a 12-byte clip and a nested 8-byte clip, the parent shows 20 bytes and **Files here** shows 12. If 11 more bytes appear inside the nested folder, the parent shows 31, while the direct growth label appears only on the nested folder.

## Decision 17 · Reuse indexed evidence

```mermaid
flowchart LR
    A[Explorer] --> B[Validate volume and report]
    Q[Folder question] --> B
    B --> C[Resolve indexed identity and ancestor depth]
    C --> D[(Current SQLite cycle)]
    D --> E[Child totals and file pages]
    D --> F[Local diagnostic tools]
    F --> G[Evidence and next step]
    E --> A
```

The folder reference consists of the latest report ID, a representative indexed file identity and an ancestor depth. Root references carry only the report ID. Each request resolves that identity in the same volume and cycle and checks containment under the monitored root. Queries use literal separator-terminated prefixes and bound parameters. No directory names are accepted as navigation commands. Search text is only a substring filter. SQLite's built-in case folding for text search is limited for non-ASCII names.

Report validation, lookup and aggregation share the store lock. This keeps navigation consistent with committed scans. Aggregation may briefly contend with background writes and scales with index size. There is no parallel directory tree, schema migration or additional filesystem traversal. Direct folder evidence is independent of whether the assistant is available. Folder turns are short-lived and require the same reference for follow-ups. No inference provider is called. Tool traces omit questions, paths and evidence rows.

## Acceptance

Run `uv run python -m pytest tests/test_folders.py tests/test_dialog.py` and run `npm.cmd test` and `npm.cmd run build` from frontend. The package checks exercise folder navigation and chat against two synthetic recordings. Review [validation](validation.md) for desktop checks that remain open.
