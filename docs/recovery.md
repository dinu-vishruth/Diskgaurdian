# Planning and recovering transfers

## Upgrade from 0.1

Finish active transfers and resolve any outstanding reviews first. If **Start with Windows** is on, disable it before changing the install path. Choose **Quit application**. Keep the previous installation and back up your private profile under `%LOCALAPPDATA%\DiskGuardianAI` with the app closed. Extract the complete new Windows ZIP to a separate private local directory. Open **DiskGuardian AI.cmd** as a standard user and check the configured drives and protection settings. You can now re-enable startup from the new location.

The app reuses the per-user SQLite database and adds a transfer journal. Old receipts have no saved content fingerprint. They cannot support a historical content check. If an older proposal expires or no longer passes validation, review a fresh proposal. Do not run the two versions together.

## Build a plan

1. In **Overview**, select a configured local NTFS drive and run an investigation. A plan is useful when free space is below your recovery target, including when it is still above your alert threshold.
2. Open **Recovery planner**. Select a different local NTFS volume and choose **Build preview**. A replaced preferred volume requires updating Settings. Confirm that the destination and its folder permissions are appropriate.
3. Review the gap, pending incoming transfers, available destination space, excluded candidates and projected shortfall. Nothing is selected initially. Tick specific files or choose **Use suggested set** and adjust it. Verify each destination under `DiskGuardian Transfers` on the chosen drive.
4. Choose **Send to Approvals**. The app rechecks the entire selection. If one item fails, the whole request fails and no new pending proposals are saved. Build a fresh preview if necessary.
5. Open **Approvals** and review the exact files individually or together. Check the source removal authorization only if you want the originals removed after verification. **Approve and run** starts the reviewed operations. To retain the originals, use **Review copy** in Storage explorer instead. Copies yield no source recovery.

A preview is single-use and lasts ten minutes. The app holds at most eight in memory. A queue attempt consumes the preview. Settings changes, clearing history and restarts invalidate previews. New investigation data, changed identities, conflicting names or reduced capacity can require a fresh plan. Pending reviews expire after 24 hours. No chat message, preview or pending proposal grants permission to move a file.

## Interpreting estimates

For example, suppose you configured a recovery target of 40 GB and have 33 GB free. Your gap is 7 GB. If your destination has 21 GB free, a 10 GB trigger and 2 GB of pending incoming writes, the allowance is 9 GB less one byte. With eligible files of 6, 5, 3 and 2 GB, the planner can propose 5 GB and 2 GB. If only 6 GB fits, it reports a 1 GB shortfall. These are illustrative inputs. The app supplies no default storage threshold.

The app deducts pending incoming copies and moves, then leaves the destination strictly above its inclusive trigger. On an unmonitored destination the same arithmetic leaves one byte with no configured trigger. Set a destination threshold if you need a larger reserve. Reservations are local estimates. They cannot stop another app from using disk space. Physical recovery can vary with compression, allocation and concurrent writes. Refresh the drive readings to check actual free space.

## Cancel or inspect a transfer

Operations run in sequence. **Cancel transfer** addresses the displayed operation during copy or either verification pass. The worker checks between 1 MiB blocks. A blocked Windows call may delay cancellation. Finalization cannot be cancelled. A cancellation or error stops the batch. Earlier verified moves remain in place. Check the other reviews before proceeding.

If Windows restarts, a drive disconnects or the app reports an interruption, preserve all available copies. Reconnect the same volumes. Choose **History → Inspect transfer**. This compares metadata at the recorded source, destination and any recorded temporary path. A metadata match alone cannot establish content integrity.

| Observation | Recommended response |
|---|---|
| A drive is offline or has changed | Reconnect the original volume and inspect again. |
| Only the original matches | Preserve it. Any retry requires a fresh review. A `.guardian-<id>.partial` file can be incomplete. |
| The destination matches the recorded identity and size | If offered, choose **Verify destination contents**. This separately authorized local read compares all bytes with the saved SHA-256 fingerprint. |
| The destination passes verification and the original is absent | Preserve and back up the verified copy. Inspection does not rewrite the original outcome. |
| Both files exist, verification fails or the result is uncertain | Keep both. Check your independent backup before taking further action. |

No interrupted operation is replayed. Inspection never deletes, overwrites or promotes a temporary file. In 0.7, a separate [partial recovery review](partials.md) can finish a verified copy or discard a matching temporary file with fresh consent. A successful inspection leaves an interrupted record marked interrupted. A verified move supports a separately approved **Review return transfer** if the original folder remains usable and the original name is free. A saved fingerprint, when available, must still match. Clearing history or letting the receipt expire can remove access to these checks and returns.

## Decision record 11 · Bounded local planning and a durable transfer journal

The preview uses the latest indexed metadata, including continued scan passes. It considers up to 1,000 of the largest indexed entries and stops after 24 eligible class B items or the configured diagnostic time budget. File checks may take longer if the OS stalls. Exclusions include protected or unknown items, unsupported streams and links, managed directories, conflicting names, changed files and previous review decisions. A shortfall applies only to this candidate set. Review scan coverage and individual files in Storage explorer before concluding that the drive lacks alternatives.

The optimizer splits this set into two halves with at most 4,096 subsets each. It finds the fewest moves meeting the gap within the allowance, breaking ties by least excess. If no set meets the goal it maximizes feasible recovery and then minimizes the number of moves. No model sees the paths or picks an authorization.

SQLite can commit a set of proposals atomically. It cannot make two independent filesystems transactional. The executor records phase checkpoints, verifies the temporary copy, finalizes without replacement and rechecks the source before any authorized removal. A process exit can occur between a filesystem change and its journal update. The app therefore preserves uncertainty and offers inspection. The local fingerprint depends on the integrity of the database. See [security](security.md), [the API](api.md) and [validation](validation.md).
