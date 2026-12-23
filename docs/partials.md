# Recovering an interrupted transfer · v0.7.0

**Keep the original until you have checked both locations.** A restart, unplugged drive or transfer failure can leave a temporary copy on the destination volume. DiskGuardian records the interruption. It never automatically resumes copying or retries source removal.

## Review a temporary copy

1. Reconnect both original local NTFS volumes. In **History → Operations**, find the interrupted or failed operation. Choose **Inspect transfer**. This step checks metadata only. Check the source, destination, temporary path and file lengths.
2. If a recorded temporary file matches and the original is intact, you may authorize **Compare temporary file**. The application reads the entire original and the temporary file locally. It checks whether every byte already copied matches the beginning of the source. Nothing changes on either drive during this comparison.
3. Check the paths, file identities, modification times, copied length, remaining bytes and destination allowance. Choose one action. Nothing is preselected. Tick the matching confirmation and use the action button. **Leave both files** closes the review without a file operation.
4. Read the separate recovery receipt in History. The original operation's outcome is preserved. A recovered copy never counts as a verified move. After finishing, you can use **Inspect transfer → Verify destination contents** to check the final copy again.

| Choice | What happens | Consequences |
| --- | --- | --- |
| Finish as copy | DiskGuardian rechecks both files, appends any missing bytes, verifies the entire copy, preserves timestamps where supported and commits the original destination name without replacement. | Source stays in place. The destination may use more space. The new copy inherits destination permissions. |
| Discard only this temporary file | DiskGuardian rechecks the full original and the temporary bytes. It permanently removes the reviewed temporary file by handle and verifies that its name is absent. | **Bypasses the Recycle Bin. No undo.** Any future transfer starts again. Logical bytes removed can differ from the observed destination free-space change. |
| Leave both files | No write, rename or removal. | A later review requires a fresh comparison in the dashboard. |

Both actions keep the original, including when the interrupted operation was a move. These permissions are single-use. Neither permission creates an automatic policy or authorizes the removal of an original file.

## When recovery is unavailable

Only a nonempty temporary file with a recorded transfer identity in the destination's **DiskGuardian Transfers** directory can qualify. An unrecognized partial filename alone never qualifies. Return transfers, a missing or changed original, a final file already present, a replaced volume, changed bytes, protected locations, active locks, alternate streams, links and unsupported file attributes can prevent recovery. Check both locations and your backup if evidence is missing. Do not rename an unknown partial file into place.

If **Finish as copy** is disabled, check for a pending destination reservation or low destination headroom. The calculation deducts other reservations and leaves monitored destinations strictly above their trigger. Only the remaining bytes must fit. The available figure is an estimate and another application may use space during recovery.

Comparison uses **Settings → Monitoring → Scan resource limits** for read speed and timeout. A timeout or cancelled comparison grants no permission. Adjust the comparison limits for large files. Review expires after ten minutes, a settings save, history reset, restart or earlier eviction. A new comparison for the same operation supersedes the earlier successful preview.

## Cancellation, verification and restart

Cancel using the active transfer progress bar during comparison, copying or verification. A blocked Windows call can delay cancellation. After an append the temporary file can be longer, even if finalization failed or was cancelled. Finalization cannot be cancelled. A fresh review always starts with the bytes present on disk.

Only **Verified** confirms completion. **Failed** means revalidation prevented execution. **Cancelled** stops before finalization. **Uncertain** and **Interrupted** require fresh inspection. A finalized file might already exist. A crash after removal may leave only the original. The previous decision is never reused. Clearing history or allowing evidence to expire removes access to the recorded recovery workflow without altering the files.

## Decision 16 — separate the original operation from recovery

The [service](../backend/partials.py) has a dedicated, authenticated [preview and decision API](api.md) outside the model tool catalog. It derives every path and identity from the retained proposal and transfer journal. It requires a qualifying original personal file, its watched volume, a recognized transfer directory, the exact NTFS temporary file ID and an absent final name. It pins parent directories and opens the original exclusively for reads. Recovery uses an existing-file handle for the temporary copy. It does not truncate or replace it.

The preview keeps a private digest of the complete source in memory. It also checks any previous verification checkpoint. The service retains at most four previews. Confirmation consumes one review and rechecks the matching metadata, protected paths, source digest, temporary bytes, volumes and reservations before changing anything. A copy is hashed again after appending, flushed and committed without overwriting. The private journal holds the final content fingerprint for later verification. Temporary file discard requires an exact byte match and keeps the original handle open until the absence check finishes.

The latest recovery receipt lives in the original proposal's JSON under `partial_recovery`. The original status is separate. An executing receipt is committed before work starts. Startup changes any unfinished recovery to interrupted. Audit events identify the operation and review, while API results and logs omit fingerprints. Journal and receipt retention follows their proposal. See [privacy and trust boundaries](security.md) and [test evidence](validation.md).

The trade-off is extra read time and exclusive access during full comparison. Recovery can reuse a large, valid prefix without granting permission to repeat an interrupted move. This feature does not repair corruption or recover data from a failed disk.
