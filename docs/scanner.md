# Intelligent scanner · v0.3

## Upgrade and first investigation

1. Finish active transfers and reviews. Disable **Start with Windows** before changing the install path. Choose **Quit application**. Back up the closed profile under `%LOCALAPPDATA%\DiskGuardianAI` privately.
2. Extract the full portable archive to a new private local folder. Open **DiskGuardian AI.cmd** as a standard user. Check the drive identities, thresholds, protection rules and startup preference. The new release adds metadata columns and indexes to SQLite on launch. It keeps your settings and receipts. A previous review may expire if new classification rules affect the item.
3. Run a fresh investigation to enable the new views. An older continuation lacks directory signatures and starts again from the root. Select **Storage explorer**. Expand the latest coverage row to see skipped entries, remaining directories and index changes. Repeat **Run investigation** to continue a limited pass.
4. To update one folder, select a file under **Largest files** and choose **Refresh this folder**. This rereads only direct entries in that file's parent. It leaves the drive queue alone. The selected file can be missing if its folder is still accessible. A partial refresh leaves the previous index intact. Run a regular investigation if a folder has links, placeholders, inaccessible objects or more entries than the configured limit.

## Understand the evidence

**Folders** shows direct files in the last pass. Growth compares complete observations for the same folder. **Categories** and **Apps** use the retained files across the current scan cycle. Choose an app to inspect its file count, category totals and a sample folder. **Show indexed files** filters the file list by the exact application label. Clear the filter with the adjacent × button.

An app label is a hypothesis. Known product layouts, Windows package directories, Steam library paths and model directories provide specific evidence. A publisher or folder name alone is a weaker clue. Shared files, renamed directories and nonstandard installs can be misleading. Unassigned bytes remain visible. A cache label never grants permission to clean a file.

Example with synthetic data. Two 4 MB entries under a Chrome cache and a 12 MB recording give an 8 MB browser cache estimate and 12 MB with no inferred owner. If the recording has a same-size twin in another folder, the group becomes visible when both entries are indexed. That observation provides no evidence that either copy is unwanted.

## Verify a pair

1. Open **Duplicates**. Groups contain different indexed file IDs with one link, equal positive logical lengths and matching extensions. Grouping reads metadata only.
2. Expand a group. Review the full local paths and modification dates. Choose two eligible files on the monitored NTFS volume. Protected, managed and unknown files are excluded from comparison. Windows locks, special streams and changes to the files or volume can also block the request.
3. Tick the one-time local read permission. Choose **Compare contents**. Keep the view open to see the result. **Cancel comparison** or the active job's **Cancel** control stops the check between blocks. The two files can be unavailable to other programs while held open.
4. **Identical** means every byte matched during this comparison. **Different** means a block differed. Cancellation, timeout or failure gives no conclusion. Another process can change files after the handles close. Preserve both copies until you understand how each is used. There is no automatic cleanup, deduplication or transfer.

Settings exposes an aggregate comparison read rate in MiB/s and a time limit in seconds under **Scan resource limits**. At the default 64 MiB/s, two 1 GiB files require at least 32 seconds to compare fully. The default time limit is 120 seconds. Slow storage or a blocked OS call can delay cancellation or timeout. These values limit diagnostic work only. Drive thresholds always come from the user.

## Decision record 12 · Evidence and incremental updates

```mermaid
flowchart LR
    A[Metadata pass] --> B[Directory cursor and signature]
    B --> C[SQLite index and report]
    F[Refresh one indexed folder] --> C
    C --> D[App and category totals]
    C --> E[Candidate groups]
    E --> G[User selects two identities and consents]
    G --> H[Validate policy, report and NTFS handles]
    H --> I[Compare bounded blocks locally]
    I --> J[Result and audit event]
```

The scanner rechecks file metadata to detect in-place writes. Directory modification time alone cannot establish unchanged contents. A continuation compares directory identity and modification time before trusting an offset. When they differ the scanner restarts that directory. A busy tree can still change during enumeration. Coverage is sampled and cannot represent an atomic disk snapshot.

The current cycle ID identifies rows observed since the last traversal began. Earlier rows are retained temporarily for change detection but excluded from current searches and candidate generation. Unchanged entries receive a timestamp and cycle update. Changed entries replace their cached metadata. At the end of the traversal, unseen rows leave the index. A retired or trimmed row means an observation is no longer indexed. It says nothing about whether a file was deleted. Cancellation before commit rolls back the index, folder baselines, report and cursor together.

The index keeps up to 50,000 files per volume with larger current entries preferred. Retention and the global cap can reduce coverage further. App rankings show up to 24 labels. The duplicate explorer shows up to 50 groups and 12 paths per group. Files with different extensions, files on different volumes and groups outside the retained sample can be missed. These bounds keep computation and response sizes predictable. The scanner needs neither elevated privileges nor a filesystem journal.

The comparison route takes a report ID and two indexed identities. The service rechecks their location, policy, size, metadata, link count, volume and handle identity. It compares read-only chunks of at most 512 KiB per file. An unequal block ends the comparison early. The app records the outcome, byte count per file and timing. It keeps no comparison fingerprint. The separate [transfer journal](recovery.md) still retains a local fingerprint for approved transfers.

See [validation and limits](validation.md), [API requests](api.md) and [security and privacy](security.md).
