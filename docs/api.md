# Local API

The packaged UI and API share a random `http://127.0.0.1` port. The launcher provides a fresh session key through the URL fragment. The frontend removes the fragment, uses tab session storage and supplies `X-Guardian` on each API request. No cookies or unauthenticated management routes are available. Do not embed the key in URLs or files. Use the same origin. The [OpenAPI snapshot](openapi.json) lists request models and field bounds. Live schema access is authenticated.

POST bodies are UTF-8 JSON objects up to 65,536 bytes with unique keys, finite numbers and a maximum nesting depth of 32. Use JSON booleans for settings. Repeated query keys and ambiguous session headers are rejected. Send an empty object for commands without arguments. Standard errors include 400 for framing, 403 for missing authorization or invalid browser origin, 409 for busy, stale or unavailable operations and 422 for schema failures. Inspect the returned operation status even on HTTP 200. A failed transfer is recorded as a decision result.

| Method and path | Request and response |
|---|---|
| GET /api/overview | Current disks, matching volume IDs, byte capacities, user limits, state, aggregate history, six recent reports per connected monitored volume, job, preferences, defaults, pending count, background status and credential presence |
| GET /api/background | [Monitoring status](background.md) with mode, last and next check, scan and alert deadlines, quiet hours, power hold, tray availability and 50 recent notifications. Times are Unix seconds or null. |
| POST /api/background/check | Send `{}` to record one capacity observation across configured drives. Returns background status. No scans or execution. |
| POST /api/background/pause | Send `{"target":"scans","minutes":60}` or use `alerts` as target. Accepts whole minutes from 1 to 1440. Zero resumes the named activity at its next eligible check. Returns background status. |
| POST /api/background/read | Send `ids` with 1–50 alert trace IDs to mark as read. Only matching current IDs are acknowledged. Returns background status or 409 if none match. |
| GET /api/forecast | Supply `drive` for a connected monitored volume. Returns the same typed forecast as `history.forecast` in Overview. No sample is added. |
| POST /api/settings | Complete Settings document. Supply one or more entries with drive letter, volume, unit, trigger and target. Optional `warning_days` per drive accepts an integer from 1 to 90 or null for off. Destination requires its current volume ID. Changes are validated before saving. |
| POST /api/investigate | Selected drive. Returns 202 when the worker starts. Poll overview for job progress and reports. |
| POST /api/cancel | Signal cancellation of the current metadata scan, folder refresh, duplicate comparison or cache checks before removal |
| GET /api/index | Supply drive and the latest report ID as report. Returns indexed file count, logical bytes, category totals, application evidence, unassigned bytes and candidate groups for the current cycle. |
| POST /api/refresh | Supply drive, report and indexed identity. Re-enumerates the direct parent and returns refreshed. Requires complete coverage to publish. |
| POST /api/duplicates/compare | Supply drive, report, exactly two distinct identities and boolean consent set to true. Returns id, outcome, compared bytes per file, size and seconds. Check for identical, different, cancelled or timed_out. Poll overview for job.completed and job.total. |
| POST /api/folders | Send drive, folder and optional offset. Returns the path, ancestor references, recursive and direct totals, categories and up to 50 immediate children ordered by logical bytes. |
| POST /api/folders/files | Same reference and offset. Optional direct, q, category and order (largest, oldest or newest). Returns up to 50 classified rows and a more flag. |
| GET /api/files | Query parameters drive, optional q, category and exact app name. Returns up to 250 indexed files ordered by size with policy explanations. |
| POST /api/reveal | Drive and indexed identity. Open the validated parent in Explorer. |
| POST /api/ask | Supply drive and text, optionally previous with the previous answer ID. For local folder questions also supply folder on every turn. Alternatively supply drive and search with a saved search ID. Returns criteria, evidence with origin, provider metrics, suggestions, next step and a trace ID. No file operations. |
| POST /api/chat/clear | Clear all in-memory conversation references in this application process. |
| GET /api/searches | Supply drive. Lists retained queries for its current monitored volume. |
| POST /api/searches | Supply drive, turn with a savable answer ID, and title. Saves only server-derived general criteria and label. |
| POST /api/searches/edit | Supply drive, id and action. Rename requires title. The delete action removes the search. |
| POST /api/provider/test | Supply the saved provider and model plus boolean confirmed set to true. Uses a synthetic request. Check ready, status, seconds, tokens and reserved_usd. |
| GET /api/proposals | Latest 500 proposal snapshots and statuses |
| POST /api/plans | Source drive, target letter and target_volume from overview. Returns a bounded preview with exclusions, target gap, destination allowance, choices, suggested set and shortfall. No grants. |
| POST /api/plans/queue | Preview id and distinct identities from that snapshot. Creates only pending moves. Returns all operation IDs and estimated_bytes or rolls the whole request back. |
| GET /api/transfers/current | Null when idle. Otherwise returns id, phase, completed and total bytes for the current phase, and cancelling. |
| POST /api/transfers/cancel | Exact active id. Requests cooperative cancellation until the finalization boundary. Check the stored outcome. A 409 means no matching cancellable transfer. |
| POST /api/transfers/partial/preview | Supply the retained operation `id` and `allow_local_read: true`. Compare the complete original and all existing temporary bytes. Returns paths, metadata, remaining bytes, allowance, `can_finish`, expiration and a single-use `review` ID. |
| POST /api/transfers/partial/decide | Supply the operation `id`, exact `review`, `action` of `finish_copy` or `discard_partial` and `confirmed: true`. Returns a separate receipt. Neither choice removes the original. |
| POST /api/transfers/inspect | Exact retained id and optional boolean verify. Defaults to metadata only. True explicitly requests a local read of the recorded destination for integrity comparison. No raw digest is returned. The can_review_partial flag indicates whether to offer a separate consented comparison. |
| POST /api/propose | Drive, indexed identity, target drive and required boolean remove. Returns a pending operation ID. The server constructs the path. |
| POST /api/decide | Exact ID and action. Choices are approved, rejected, skipped, protect_file, protect_folder or restore. Restore creates a new pending operation. |
| GET /api/maintenance | All active and suspended rules and up to 100 recent receipts. Excludes private fingerprints. |
| POST /api/maintenance/preview | Monitored drive letter, volume ID and `allow_local_read: true`. Returns a single-use preview, exclusions and coverage. |
| POST /api/maintenance/decide | Preview ID (`preview`), wheel `identity`, `confirmed: true` and `action`. Use `remove_once` for a receipt or `authorize_identical` with integer `minimum_hours` (1–87600) for a rule. |
| POST /api/maintenance/revoke | Supply the rule `id` to revoke it, including while its drive is offline. |
| GET /api/history | Up to 300 recent structured events with trace IDs |
| GET /api/models | Discover installed local Ollama models without generating a response |
| POST /api/credential | Write-only key. An empty string removes it. |
| GET or POST /api/notes | List local notes, save body with optional id, or delete a given id with an empty body |
| POST /api/forget | Clear history, notes, index, baselines, proposal records, pip rules, receipts and continuation cursors |
| GET /api/schema | FastAPI OpenAPI specification |
| POST /api/quit | Ask the server to stop when idle |

Maintenance never accepts a path, pattern or hash from the caller. Treat only a receipt with `status` equal to `verified` as a confirmed removal. A rule response indicates permission only. On connection loss check History before requesting another preview. See [cleanup semantics](cleanup.md).

Recovery plan preview IDs are single use. They expire after ten minutes and can be evicted sooner. Request a new preview after any queue error. The server accepts no client-supplied paths, byte amounts or permissions in a preview or queue request. Each reviewed move still needs its own authenticated decision. The UI sends a sequence of decisions for a confirmed batch and stops if an item does not verify. See [recovery semantics](recovery.md).

## Partial recovery

[Recovery reviews](partials.md) last at most ten minutes and accept no paths or caller-supplied file IDs. After a dropped connection inspect the existing receipt first. Use the original operation ID for progress and cancellation. The comparison phase is `checking_partial`. Finalization cannot be cancelled.

The latest recovery outcome appears as `partial_recovery` on the original proposal. Only `verified` confirms completion. Other statuses include executing, failed, cancelled, uncertain and interrupted. `verified_removed` counts discarded temporary bytes on the destination only. `free_delta` is the signed change in destination free space and can be null. The original transfer status is unchanged.

## Forecast fields

`status` is one of `collecting`, `stale`, `steady`, `variable` and `projected`. Use `detail` to explain missing or tentative values. `free` is live and `latest` is the most recent comparable sample time. `daily`, `recent_daily`, `slow_daily` and `fast_daily` are bytes consumed per day. `checks` and `median_error` describe earlier one-day estimates. `consistent` indicates sufficient trend evidence for a warning. It grants no authority.

`trigger_days` and `full_days` are zero for conditions already observed. A null value means beyond the 90-day horizon for a projected trend and unavailable for other statuses. The historical `days` field mirrors `trigger_days`. The outer `history.daily` is the net rate over retained history. See [method and bounds](forecast.md).

## Read-only example

```json
{"drive":"C","text":"Which folders grew recently?"}
```

Drive values are single uppercase letters. Capacity, change and file size fields use bytes. Positive usage changes mean less space free. Timestamps use Unix seconds except the string-encoded nanosecond metadata fields. Treat directory totals, inferred applications and duplicate candidates as estimates. No schema default supplies a free-space trigger.

## Tool contract

The model-facing operation is `inspect` with a validated Selection containing one catalog name and a result count from 1 to 20. A Plan has at most eight selections per response, further limited by the per-investigation budget. Results contain the diagnostic name, status, measured duration, optional error type and bounded label/value pairs. See [catalog and dispatcher](../backend/agent.py). Read-only permissions are implicit in the fixed catalog. The scan diagnostic describes existing coverage. Real scans require a dashboard request or scheduler event. Planning tools calculate evidence and explain permissions without submitting grants. Only the authenticated application can create a pending proposal. A model never receives the session token.

## Folder navigation example

Send the latest report ID from the selected volume in the first `POST /api/folders` request. Substitute a real report ID for this synthetic one.

```json
{"drive":"C","folder":{"report":"0123456789abcdef0123456789abcdef"}}
```

For subsequent requests pass a returned `children[i].ref` or `crumbs[i].ref` as `folder`. Offsets start at zero. For `POST /api/ask`, include the same folder and optionally a previous answer ID. A 409 for a changed report requires a new selection. Folder turns cannot be saved or combined with a saved search. See [examples and limitations](folders.md).
