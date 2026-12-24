# User manual

## First run

For a portable installation, follow the [archive and installation checks](release.md) before first launch. Keep the data profile separate from the program files.

Choose **Preview dashboard** to see current free and total capacity without configuring the application. Click **Settings** to return to the wizard. Setup requires a monitored local volume, unit, trigger and target. A destination preference is optional. GB uses 1,000,000,000 bytes. Percentage refers to free space as a share of total capacity. Each setting is rounded up to a whole byte. The target must exceed the trigger even after rounding and cannot exceed capacity.

Monitoring starts after saving if enabled. An already low drive may start a metadata investigation immediately. A trigger is inclusive. Once low, the drive stays low until the recovery target is reached. The investigation and alert cooldowns are independent. **Monitoring** controls scheduled checks. **Run investigation** works manually with scheduling off.

The scheduler checks the local clock after sleep. A missed daily scan runs on the next eligible check. Battery saving delays automatic scans. Quiet hours silence alerts only. Left-click the tray icon to open the dashboard or right-click for quick controls. Tray visibility changes when you save. Use the bell for the [monitoring panel and alert inbox](background.md). **Pause scans** defers automatic maintenance too. **Mute alerts** leaves maintenance eligibility unchanged. Both timers allow capacity checks to continue. Windows may suppress delivery.

## Plan ahead

Open **Overview → Capacity forecast** to compare recent and typical consumption, check how accurate earlier estimates were, and try freeing or consuming space in the calculator. **Settings → Free space** has an optional early warning per drive. Leave it blank for no advance warning. This setting only affects notices. See the [forecast guide](forecast.md) for interpreting the range, data requirements and limitations.

## Investigate

1. Select a drive card in Overview. Check the free-space bar, alert marker, forecast and recent investigations. Grey or unavailable fields indicate insufficient evidence. A disconnected or replaced volume requires reconnection or a new watch.
2. Select **Run investigation** and expand the coverage row. Another pass continues the directory queue. Cancel stops the current pass without replacing its previous index. Check **History** for the outcome.
3. In **Storage explorer**, select Folders, Categories or Apps. Open a tile or list entry in the [folder map](folders.md). Choose **Files here** for direct files or **Include subfolders** for all descendants. Sort by size or modification date. **Ask about this folder** opens a local conversation covering the folder and its descendants. **Exit folder mode** returns to drive-wide questions. Search matches local path text. File details include timestamps, link count, inferred associations, policy and a containing-folder shortcut.
4. In **AI assistant**, select the correct drive first. Ask what grew this week, where the largest files are, which apps may own storage, or what a move would do. Tool rows distinguish observations, estimates, recommendations and hypotheses. Chat does not modify settings or files. Ask follow-ups like “Can I move those?” after a file list. **Save search** keeps a general query for later. **Clear chat** resets references while retaining saved searches. See the [assistant guide](assistant.md).
5. Add one absolute Windows path per line under **Settings → Protection**. These entries protect against changes while allowing metadata display. Review the built-in classifications in [Security](security.md).

File sizes are logical lengths. Allocated clusters, compression, hard links, reserved space and simultaneous writes affect physical free-space changes. App associations come from folder names. The inferred profile is not the NTFS security owner. Duplicate candidates match size and extension only. To verify a pair, open **Duplicates**, select two files, review their full paths, allow a one-time local read and select **Compare contents**. See [scanner controls and limits](scanner.md) for folder refresh and app analysis. Windows access times are omitted because they may be disabled or delayed.

## Plan toward your target

Choose **Recovery planner** from the sidebar or **Plan recovery** from Overview. Select a destination and build a preview. Compare the suggested set with your own choices, including destination headroom after pending transfers. Select **Send to Approvals** when ready. Read the [full planning and recovery workflow](recovery.md).

## Copy, move and return

Select a B file, choose another local NTFS drive and select **Review copy** or **Review move**. The destination is the root-level `DiskGuardian Transfers` folder on that drive. The app must have permission to create or write there. Check that the destination volume and its access permissions are appropriate. Existing files are never replaced.

**Copy** retains the source. **Move** explicitly authorizes source removal after verification. Absolute references, shortcuts and playlists may break. The destination inherits its folder permissions. Windows alternate streams such as download origin markings block a transfer. Use Windows Explorer for unsupported files after your own review.

**Approvals** displays the exact paths, evidence, dates and expected logical recovery. Approve an individual item or tick items and review the exact batch confirmation. Moves require ticking the explicit source removal authorization before **Approve and run** becomes available. You can cancel during copy and verification. Finalization cannot be cancelled. Each item is processed separately. A failure stops the remaining batch and does not roll back earlier verified transfers. Reject or skip to suppress that recommendation. A skipped item needs a fresh proposal. Protecting a path or saving settings expires other pending reviews. An approval expires after 24 hours and never becomes a standing policy.

For a verified move, choose **History → Review return transfer**. Approve the reverse move separately. The original directory must still exist, the original name must be unused and the destination copy must remain unchanged. There is no automated undo for a copy or repeated reversal chain.

## Cleanup

Select the monitored NTFS drive containing your default Windows pip cache. Under **Cleanup**, consent to a local read and choose **Inspect cache**. Review the full path, size, modification date and package. Skip anything you might need for offline installation.

**Remove once** permanently removes the selected wheel now. **Enable this rule** saves permission for scheduled low-storage removal of this wheel and byte-identical rebuilds at the same location. Set the minimum age in hours. Neither option is selected by default. Use **Revoke** to withdraw a rule. Removal bypasses the Recycle Bin. There is no undo.

Check **History** for the outcome and any remaining gap to your target. See [cleanup and troubleshooting](cleanup.md) for the evidence requirements, recovery limits and rule suspension conditions.

## Recovery and memory

If an interruption or error is reported, inspect both full paths before trying again. Use **History → Inspect transfer** to see the source, destination and any recorded `.guardian-<id>.partial` location. If available, **Verify destination contents** performs a local integrity check with separate confirmation. Never treat a partial file as a complete backup. If the original is missing, preserve the destination, verify it independently or recover from a backup. After interruption the app marks in-flight operations for review and never replays removal. A final file can exist even when the last status could not be recorded.

If a transfer left a recorded temporary copy, open **History → Inspect transfer**. You can consent to a local comparison of the original and temporary bytes. After a match, choose to finish the copy or permanently discard only the partial file. Both paths retain the original and require separate confirmation. Discard bypasses the Recycle Bin. Check the [partial recovery guide](partials.md) before proceeding.

The optional **automatic index cleanup** permission covers only DiskGuardian’s own cached file rows on the database drive during low-space scheduled investigations. The report remains. A later scan rebuilds the index. It can reclaim little or no physical space. For larger gains, review personal transfers or use a supported maintenance option in the owning app. DiskGuardian does not reconfigure Windows Storage Sense.

Settings edits persist immediately on save. In History you can inspect recent reports, actions and decisions, add or edit private notes and clear local investigation history. Clearing removes saved searches, conversation context, return receipts, pending proposals, pip rules and maintenance receipts. It keeps settings, the credential, monitor state, monthly usage accounting and a record of the reset. Remove the key separately in Settings. Close other open dashboard tabs to discard in-memory views. Before uninstalling, disable Start with Windows, quit and keep any files transferred outside the application directory. Profile data lives under `%LOCALAPPDATA%\DiskGuardianAI`.
