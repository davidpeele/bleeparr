# Changelog

## Unreleased

- Recover automatically from rejected subtitle language, coverage and timing by trying other sidecars, embedded tracks, and up to five ranked Subliminal results. Use canonical manager identity and release details; require downloaded candidates to match sampled speech before processing.
- Add an online subtitle search setting and show candidate decisions in Activity. Preserve selected extracted/downloaded subtitles for original retention.
- Record every subtitle source in the candidate list, including when a video has no embedded text track, when online search is off, and when it finds nothing. The log now explains an empty online search with per-provider counts and notes when OpenSubtitles.com needs an account to download.
- Add optional OpenSubtitles.com username and password settings. OpenSubtitles.com lists subtitles without an account but only downloads with one; the password is hidden in Settings and passed to the search through the environment, never on the command line or in logs.
- Read subtitles saved as UTF-16 (with a byte-order mark) or Windows-1252 as well as UTF-8; the language check still runs afterwards.
- Add an opt-in "Also replace releases whose subtitles are unusable" setting. When every subtitle candidate fails, Bleeparr applies the same history checks, cooldown and 30-day limit as damaged-file recovery and asks Sonarr or Radarr for a different release. Activity offers "Check release match" for these failures, and "Blocklist & search" when the setting is on.
- Skip files that are already cleaned, by completion record or by filename tag, both when scanning and again just before processing. Completion records still match after a drive remount changes device or inode numbers; publication checks stay strict.
- Mark earlier failed, blocked or review attempts in Activity as resolved when the same title later completes.
- Add a "Profanity Removed" label in Plex to matched cleaned items, alongside the synopsis note.
- Do not hold a TV episode for title review only because the file's internal title is the episode name.
- Add a "Hide completed jobs" checkbox to the Activity filters. It is remembered in the browser, and choosing "Completed" as the status still shows them.
- Activity now always shows failed, blocked, review, waiting and running jobs, however old, instead of only the latest 300 jobs. A later completion of the same title is included so fixed failures still show as resolved.
- Add an "Ignore" action for failed, blocked, review and no-match jobs, with a "Hide ignored jobs" filter. Ignored files are not queued again by scans and are not counted as cleaned; Retry undoes it.

## 3.0.0 — 2026-09-30

Complete rewrite of the web application formerly called Bleeparr 2.0.

- FastAPI/React interface with a durable SQLite queue, restart recovery, monitoring, library filters, and readable Activity results.
- Local speech refinement with a pinned compatible decoder/runtime; dependency failures cannot silently become subtitle fallback.
- English audio selection, actual subtitle language/coverage checks, sampled timing checks, and internal title/cut verification.
- Distinct no-match and skipped outcomes; scoped review before unusually broad muting.
- Full decode validation, guarded replacement, durable publication receipts, and explicit targeted reprocessing.
- Optional bounded original retention outside libraries, with verified copies and expiry-aware reprocessing.
- Offline model readiness checks; optional Plex notes, SMTP outbox, and verified damaged-release recovery.
- Generic setup defaults, complete operator/maintainer documentation, synthetic screenshots, MIT license, and app icon.

The bundled processing CLI is carried forward unchanged by this web-release preparation. No changes are made to the separate CLI project. There is no automatic migration from legacy databases or old success labels.

## Earlier versions

The legacy web application was named 2.0, with repository tags in the `v0.2.0*` family. Scrubbed source snapshots are retained for reference; they are unsupported.
