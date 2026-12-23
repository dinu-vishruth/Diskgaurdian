# Capacity forecasts in 0.6.0

## Reading the dashboard

Select a monitored drive on **Overview**. **Storage outlook** shows estimates for your free-space trigger and for zero free bytes separately. A drive at or below the trigger already meets the measured condition. Some applications may refuse writes before free bytes reach zero.

**Capacity forecast** shows the data behind those estimates. Select 7, 30 or 90 days. The blue line shows projected free space at the typical rate. The shaded band shows the effect of using slower and faster observed rates. The dashed line marks your own trigger. Identical rates produce a single line. Estimates stop at zero. An estimate beyond 90 days is reported without an exact date.

| Label | Interpretation |
| --- | --- |
| Collecting data | Leave monitoring on. The estimate needs four comparable observations spanning roughly three days. Frequent checks in one day cannot substitute for additional days. |
| Stale readings | The most recent check is over 36 hours old. Reconnect the drive and resume monitoring. |
| Variable use | The evidence disagrees about the direction of consumption. Recent cleanup, downloads or periodic jobs can cause this. |
| No sustained loss | Recent readings show no decrease and the longer trend does not support a depletion estimate. |
| Tentative estimate | Positive consumption supports a projection. Limited history, changing rates or large recent errors prevent advance warnings. |
| Consistent trend | Recent and longer-term consumption passed the checks below. Changes in activity can still invalidate the projection. |

A retention period shorter than a week can prevent advance warnings. Keeping more than 30 days supports longer historical comparisons. Forecasts use at most the most recent 30 daily intervals. Viewing the forecast does not write samples. Capacity checks alone supply the evidence. No new filesystem investigation is required.

## Try a change

Expand **What if I free up or use more space?** and select **Free up** or **Use**. Enter an amount in decimal GB. The calculator adjusts free space once, then applies the same rate. It rejects amounts outside the drive’s available or occupied capacity. The figures stay in the dashboard tab and do not reserve space, grant permissions or modify settings. The baseline chart remains unchanged.

For example, a synthetic drive with 50 GB free, a 10 GB trigger and consumption of 2 GB per day would reach its trigger in 20 days and fill in 25 days. Freeing 6 GB would extend both estimates by three days if the trend continued. A copy to another drive leaves the original in place and cannot be counted as space freed.

Ask **When will my drive run out of space?** in the assistant. A dedicated forecast request uses local calculations even with a provider selected. Saving this search stores its criteria. A rerun uses the latest available history and current free bytes.

## Optional advance warnings

In **Settings → Free space**, enter 1 to 90 whole days for any drive where you want a warning. Clear the field to turn it off. The default is off for existing and new watches. Enable background monitoring and notifications. The tray must be enabled for desktop delivery. Windows can suppress display. History records the warning decision.

During scheduled checks, an advance warning can appear if the consistent estimate falls within the chosen lead time and actual storage is healthy. Quiet hours and notification cooldowns apply. Low-space and sudden-growth notices take priority. Advance warnings never delay a real low-space alert. They cannot initiate an investigation, propose files, grant permission or run cleanup.

The warning is recorded once per episode. It can rearm after stable or increasing free space, a consistent estimate more than 25% beyond the requested lead time, a forecast outside the 90-day horizon, a change of warning preference, or an actual low-storage episode and recovery. Restarting the application preserves the warning state.

## Decision 15 — bounded, deterministic forecasting

The history reader uses the existing SQLite time index. The same calculations serve the dashboard, scheduler and [local API](api.md). The service selects a single volume and its latest uninterrupted capacity size. Readings in the future are excluded. Invalid capacity measurements and resizing separate series. Historical charts return at most 240 points, independent of the forecast calculation.

1. Use the latest recorded sample and the nearest reading within six hours of each preceding 24-hour mark, back to 30 days. Stop across a gap greater than 60 hours. Require at least four readings spanning 66 hours and a final sample no older than 36 hours.
2. Calculate each pair's change in free bytes divided by elapsed days. A positive value indicates consumption. The median of these slopes is the typical daily rate. Use the last four observations for the recent rate. The lower and upper quartiles describe slower and faster scenarios. The historical net figure uses the two endpoints of the retained series and can differ substantially.
3. Require positive lower-quartile and recent rates and a net decrease over the forecast sample before extrapolating. Divide current free bytes above the configured trigger by the median rate. Repeat with all current free bytes for time to full. The estimates assume constant future demand and contain no planned cleanup.
4. Check up to seven recent intervals of 18 to 30 hours each. At each step, fit the same median slope using at least four earlier observations. Starting from the preceding reading, compare predicted free space at the held-out time against the actual reading. Report the median absolute error in bytes. These retrospective checks measure short-term error. They do not establish long-range accuracy.
5. Advance warnings require at least seven observations over 138 hours, three usable error checks, an upper quartile no more than twice the lower quartile, a recent rate within half to twice the typical rate, a median error at most one day of typical use and a last tested error at most two days of use. These are conservative evidence requirements. Every storage trigger and recovery target comes from the user.

This approach limits the fit to 465 pairs, reduces bias from repeated checks and needs no ML runtime, network connection or new file inventory. It cannot anticipate future downloads, scheduled backups, seasonal patterns or retention changes. The band conveys historical variation and has no fixed coverage probability. See [validation](validation.md) for test results.

## Upgrade

Quit the previous version and back up the closed local profile privately. If moving the installation, disable **Start with Windows** first. Extract the complete new package into a private directory, launch **DiskGuardian AI.cmd** as a standard user and review startup preferences. Existing samples are reused. The warning preference and monitor state use optional fields in the existing SQLite configuration. No new cleanup policies or provider permissions are created.
