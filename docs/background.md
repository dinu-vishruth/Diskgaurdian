# Background monitoring and alerts · v0.9.0

## Everyday controls

Choose the monitoring status or the bell in the header. The panel covers all configured drives. Changes made from the tray appear on the next dashboard refresh.

- **Check capacity only** records current capacity and updates the low-space latch. It works in manual mode. It does not scan files, run maintenance, call a model, submit an alert, grant an approval or reschedule the next check.
- **Pause scans** defers automatic threshold and daily investigations, including automatic maintenance. Capacity checks and eligible alerts continue. Manual investigations remain available. A busy operation must finish or be cancelled separately.
- **Mute alerts** temporarily suppresses low-space, unusual-growth and early-warning notices. Capacity checks, scans and previously authorized automatic maintenance continue. To defer maintenance too, pause scans separately.
- Choose 15 minutes, 1 hour, 4 hours or 24 hours before starting a timer. Each can be resumed separately. Timers use the PC clock, persist across restarts and apply to all watches. Eligibility is evaluated at the next scheduled check. Resume does not run an immediate job.
- The bell counts unread entries among the latest 50 retained notifications. Mark individual notices or the displayed set as read. New arrivals keep their unread state. Older events remain subject to History retention. Acknowledgement has no effect on review decisions or alert cooldowns.

**Settings → Monitoring** controls the persistent schedule, quiet hours, battery saving, tray visibility, Windows sign-in startup and notification preferences. Quiet hours span midnight when the end precedes the start. Equal endpoints silence alerts all day. Neither quiet hours nor temporary muting consumes an alert cooldown. If a low-space condition still exists at a later eligible check it can produce a notice. Missed banners are never replayed.

## Windows tray

Left-click to open the dashboard. Right-click to open the dashboard, record a capacity check, or pause and resume scans or alerts. Tray pauses last one hour. Controls are limited to the current mode. Before setup only the dashboard is available. The icon preference applies when you save. The command-line option `--no-tray` overrides it for that process. Closing the dashboard keeps the process running. **Quit application** stops it when idle.

**Submitted to Windows** means the shell accepted the request. Windows settings, quiet modes or user absence may prevent display. **In app only** means no desktop request was made. **Windows request failed** leaves the evidence available in the panel. **Delivery unknown** includes legacy alerts and interruptions after recording a notice. Legacy entries without a trace ID have no unread badge.

## Decision 18 · One scheduler and two temporary controls

```mermaid
flowchart TD
  Tray[Windows tray] --> Controls[Validated local controls]
  UI[Dashboard] --> Controls
  Controls --> Gate[Shared job gate]
  Gate --> Check[Capacity-only observation]
  Gate --> Timers[(SQLite timers)]
  Timer[Interval, local daily deadline or resume] --> Gate
  Gate --> Scheduled[Scheduled capacity check]
  Scheduled --> Alerts[Quiet hours, mute and cooldown]
  Alerts --> Inbox[(Local alert evidence)]
  Inbox --> Shell[Optional Windows request]
  Scheduled --> Policy[Battery, scan pause and eligibility]
  Policy --> Scan[Bounded investigation]
  Scan --> Rules[Existing maintenance policies]
```

The scheduler uses the earlier of the next interval and next local daily deadline, including tomorrow. An eligible daily investigation runs once per date per volume. A threshold investigation after the daily time satisfies that day’s investigation. Wake events coalesce, the job gate rejects overlap, and an inaccessible drive cannot hold up later watches after an I/O error. There is no queue of missed cleanup operations. Power or clock changes cause a new eligibility check. The tray window receives [automatic resume messages](https://learn.microsoft.com/en-us/windows/win32/power/pbt-apmresumeautomatic). The polling loop also detects large wall-clock jumps without a tray window.

The hidden window keeps the [notification icon](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shell_notifyiconw) separate from the monitoring thread. The [popup menu](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-trackpopupmenu) returns a fixed local selection. No command strings, approvals or file paths are accepted. The worker uses the same gate as the dashboard. App startup remains per-user and opt-in.

The existing SQLite `kv` table holds Unix timestamps in `pause:scans`, `pause:alerts` and `last_capacity_check`, plus up to 50 acknowledged trace IDs in `alerts_seen`. The `events` table stores the notification trace, drive letter, measured free space, trigger, reason and shell submission outcome. A partial index supports recent alert retrieval. History erasure clears the inbox, acknowledgements and last check while preserving active safety pauses. No new service or model is required.

## Acceptance and limits

Run `uv run python -m pytest tests/test_background.py tests/test_api.py tests/test_forecast.py`. Run `npm.cmd test` and `npm.cmd run build` from frontend. See [validation](validation.md) for the packaged checks.

The displayed next check is a scheduled deadline. Busy work, sleep and disconnection can delay it. Battery status reflects the last scheduled power check. Timer expiry depends on the local system clock. The app must be running in the signed-in session. Test real tray selection, banner visibility, sign-in and sleep on disposable Windows 10 and 11 machines before deployment.
