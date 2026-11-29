# Eldoret Alexa & Announcements pilot — 29 November 2026

This branch is not deployed. Existing main branch, Bulldog services and Alexa routines are unchanged.

## Stage 1: dry run
- announcement_rules.py: conservative event detector, no network calls.
- announcement_service.py: separate loopback-only process, port 8766, private settings/activity under ~/.config/eldoret/announcements (0700 directory, 0600 files). Master disabled after every restart; only Kitchen room available; no live Amazon call.
- announcements.html: compact settings and audit UI; connector.py serves the local copy at /announcements.html and restricts API to domestic LAN/loopback with same-origin writes.
- connector.py: reads existing in-memory snapshots without triggering cloud refresh; export loopback only. Nerd Central 2.20 header link is branch-only. Existing static loader reads main, so the link will not appear on a deployed existing dashboard until explicitly promoted or locally staged.
- test_announcement_rules.py: synthetic tests, not yet executed on Bulldog.

## Before deployment
1. On an isolated checkout of this branch, run:
   python3 -m py_compile connector.py alexa-pilot/announcement_rules.py alexa-pilot/announcement_service.py
   python3 -m unittest discover -s alexa-pilot -v
2. Inspect diffs against current main and rebase if needed; never replace newer live connector edits. Back up live connector and service config first. Confirm actual service unit, checkout and static routing. Avoid enabling any new startup service until manual trial succeeds.
3. Install the pilot files in ~/eldoret-alexa/pilot (not the login-data folder contents), with private permissions. Start the service manually using python3 ~/eldoret-alexa/pilot/announcement_service.py. Only after reviewing connector diff, stage the cache/proxy routes and restart connector in a controlled window. Do not bind 8766 to LAN. Keep master and room/events off.
4. Review cache and service health on Bulldog; confirm exact appliance names/types, SSE event semantics, Ariya last_vehicle_update age and Zappi status codes; renew fridge token privately if necessary. Confirm UI on iPad via /announcements.html. Observe real completions with simulated decisions.
5. Note passive-only limitation: existing snapshots may age when dashboards are closed, and cache locks can briefly be busy; no additional cloud requests are made by pilot. Verify baseline refresh source before autonomous operation. Fridge delay is measured from first observed open after closed, not exact physical opening.
6. Live speech is a separate gated stage: reuse proven ~/eldoret-alexa/venv and existing stored login implementation after reviewing local speak-test.py without exporting credentials. Fixed messages and exact Kitchen Echo Show device only, no arbitrary text/targets or group. Validate permissions, single-flight sender, timeouts, no automatic retry after uncertain outcome, persistent pre-send dedup and manual test. Preserve existing routines and volumes. No live sender exists in stage 1.

## Rule decisions
Explicit Home Connect ProgramFinished only, new after baseline, no cancelled/idle/countdown inference; exact type plus unambiguous room name. Thirty-minute dishwasher dedup window in persisted log is conservative (could suppress an unusually short second cycle). Zappi explicit Complete after observed charging, corroborated by fresh plugged-in non-charging Ariya; interrupted, paused, unplugged or unavailable are suppressed. Fridge requires fresh closed-to-open observations, five-minute default, one per observed opening. Quiet hours 22:00–07:00 Europe/London; same start/end means always quiet. Suppressed events are not queued. Save/mute resets baseline; no historical catch-up.

## Rollback
Stop the pilot process, restore backed-up connector if it was staged, remove the optional navigation link, keep existing Alexa authentication files intact. Do not delete the activity log unless explicitly requested.
