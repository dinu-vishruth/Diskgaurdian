# Safe cleanup in 0.5.0

**Removal is permanent. It bypasses the Recycle Bin.** A cached wheel may be the only copy you can reinstall offline. Keep it if the source, network access or build tools could be unavailable. DiskGuardian cannot restore removed wheels.

## Getting started

1. To upgrade, disable startup in the old installation if relocating it, quit DiskGuardian and back up the closed profile privately. Extract the complete new portable package into a fresh private folder. Launch **DiskGuardian AI.cmd** as a standard user. Re-enable startup there if desired. The existing profile gets two additional tables. Upgrading grants no pip permissions.
2. Configure a watch for the local NTFS volume that holds the current user's Windows Local AppData folder. Choose a free-space trigger and a larger recovery target. A custom DiskGuardian data directory disables this integration.
3. Open **Cleanup**. Read the local inspection notice, check the box and choose **Inspect cache**. This allows one local read of eligible wheel archives and their source records. No package code runs. The preview lists paths, sizes, dates, identities and exclusion counts. A partial inspection can miss entries.
4. Select one wheel. Check its path, name, size and offline value. **Skip for now** closes the review. To exclude a location, add it to protected paths in Settings.
5. Choose exactly one permission below and tick its confirmation box. The preview expires after ten minutes, a settings change, application restart or earlier eviction. One decision consumes it. The server retains at most four previews in memory.

| Choice | Effect | Future authority |
| --- | --- | --- |
| Remove once | Recheck the selected file and remove it immediately if eligible, even on a healthy drive | Grants none |
| Enable this rule | Save a permission after revalidation. No immediate removal. | Includes this wheel and byte-identical rebuilds in the same cache location. Requires a user-selected minimum age of 1 to 87,600 whole hours. |

Existing rules remain separate. Review **Automatic pip rules** across all drives and use **Revoke** to withdraw any rule, even for an offline drive. Revocation cannot undo a committed operation. A suspended rule requires revocation and fresh review. Changes to protection or the corresponding watch suspend affected permissions. Turning monitoring off pauses scheduling. Clearing history deletes rules and receipts. The index setting controls only DiskGuardian's own SQLite metadata.

## When a rule can run

A scheduled threshold or daily investigation must observe a low episode with free space at or below your trigger. Manual scans, chat and requests for forecasts cannot run a rule. The service enforces the per-volume cooldown and attempts at most one wheel per scheduled investigation. Age is measured from the later of creation and modification. Absent or too-recent wheels are skipped. Eligibility is checked again before disposition, including a fresh capacity sample.

The service suspends the rule and journals the attempt together before destructive work. Only verified success reactivates it. Cancellation is possible during checks. Once the final disposition begins there is no rollback. A crash, failed verification or interruption cannot silently replay the attempt. Reaching the recovery target is never guaranteed and a remaining shortfall grants no extra permission.

## Reading History

| Status | What to do |
| --- | --- |
| Executing | Wait for verification. If interrupted, restart the application and check History. |
| Verified | The reviewed file was removed and the service confirmed its absence on the same volume and cache root. Check the measured free space. |
| Failed or cancelled | The checks stopped before the removal request. Check for locks, protection, changed content, low resource limits or a recovered drive. |
| Uncertain or interrupted | The file may already be gone. Inspect the path and source record before taking further action. Never assume success from a disconnected browser. |

For example, removing a synthetic 8 MiB wheel while another application writes 12 MiB could show 8 MiB verified logical removal and a negative 4 MiB free-space change. Allocation and other activity affect the reading. The remaining gap is the positive difference between the configured target and the actual final reading, or zero if the target was reached. History shows the most recent 100 attempts. Retention applies to receipts independently of standing rules.

## Decision 14 — Why the scope is narrow

The [pip cache command](https://pip.pypa.io/en/stable/cli/pip_cache/) accepts a removal pattern. Two builds can share the same filename in distinct locations. A pattern cannot bind the operation to one approved open file. DiskGuardian therefore performs a single NTFS disposition through the validated exclusive handle. It does not invoke pip, a shell, or an arbitrary executable. The [pip cache layout](https://pip.pypa.io/en/stable/topics/caching/) can change. Unknown layouts remain ineligible.

- Windows resolves the known Local AppData folder. Only the default `pip\Cache\wheels` subtree and the recognized four-level hexadecimal shard layout qualify. Environment overrides, custom roots, HTTP caches, installed packages, private sources, virtual environments and other package managers are outside this integration.
- A candidate must have a recognized name, a bounded [wheel directory](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) with matching METADATA, WHEEL and RECORD entries and a sibling `origin.json` describing a matching public PyPI source archive with SHA-256. Checks inspect metadata and hash bytes locally without extracting package contents. This evidence cannot establish authenticity, lack of use or future source availability. The source record and neighboring files remain in place.
- The inspector limits each wheel to 256 MiB, the source record to 16 KiB, the archive directory to 1 MiB and 4,096 entries, wheel hashing to 512 MiB per pass and results to 24. Configured entry, time, enumeration rate and comparison throughput limits also apply. Open files may briefly be unavailable to pip. Avoid inspecting during an installation.
- Protected paths, unsupported attributes, links, alternate streams, cloud placeholders and locks prevent approval. Ancestor handles prevent directory replacement during the critical operation. One-time decisions bind the original file and source metadata and both byte fingerprints. Recurring permission allows a new file ID only at the same reviewed path on the bound volume and cache root, with matching size and both fingerprints.
- Rules store local paths and fingerprints in the private profile. A maximum of 50 rules includes suspended entries. The assistant has no execution or authorization tool. The authenticated [maintenance API](api.md) accepts references from the review, never a supplied path.

See [validation](validation.md) for synthetic test coverage and [security](security.md) for the same-account trust boundary.
