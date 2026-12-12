# ULT-DL V2.2 — Termux owner-controlled foundation

V2.2 extends the V2.1 Python/SQLite foundation. It is an incremental candidate build, not the native Android app and not yet a fully end-to-end certified release. Use only for media you own or are authorised to download.

## Install / upgrade

1. Extract the ZIP in Termux-accessible storage.
2. `cd` into `ult-dl-v2.2-termux`.
3. Run `bash install-termux.sh`.
4. Start with `ult-dl`.

The installer backs up the old engine, legacy shell script, config and SQLite DB under `~/ult-dl/backup/`. It does **not** delete or replace your existing `~/.ult-dl/config.json`, history database, queues, failed lists, download archives or completed media. The V2.2 engine adds new SQLite columns in place. A backup is made before installation.

If dependencies are missing, the installer tells you what to install; it deliberately does not run `pkg update` or a large package upgrade automatically. Commands:

- `python -m pip install --user 'yt-dlp[default]'`
- `pkg install ffmpeg curl`
- `pkg install nodejs` (recommended for yt-dlp JavaScript runtime support)
- `termux-setup-storage` (only if you want shared Android storage)

## V2.2 additions

- Active download screen: progress bar, percentage, downloaded/estimated bytes, speed and ETA when yt-dlp provides them. URL is shown only on the active download screen; logs redact URLs and credentials.
- During download, type `p` then Enter to pause/resume, or `s` then Enter to stop and retain partial data. Ctrl+C also stops. This is a foreground Termux process; keep the session alive.
- Size guard: configurable MB threshold (default 1024 MB), metadata-based estimate before transfer where available, and a decision point when observed downloaded bytes reach the threshold. Choices: continue, stop/retain, stop/delete temporary partial data, restart at lower quality, or change limit.
- Destination selection: default, last-used, or custom path; optional permanent default per media type. Shared Android storage requires `termux-setup-storage` and appropriate permissions. Open file/folder and copy path use Termux:API commands when installed.
- Extended SQLite history: title, URL (private), uploader/channel, duration, resolution, extractor/platform, thumbnail reference, codec, quality, estimated/actual bytes, destination and status. Existing V2.1 rows are preserved. History checks whether the recorded file still exists.
- Same-URL history check before transfer; shows earlier quality, size, date and path. URL itself is not printed in history.
- Owner settings: download enable/disable, maximum-size threshold, speed cap, destination, and background/queue/network preference flags.
- Retains batch, failed-URL retry, archive, media conversion, and history functions.

## Important limits (not hidden)

1. A metadata size is an estimate, not a promise. Some sites provide no usable estimate. Actual size may exceed the threshold between progress updates (e.g. a large fragment); the prompt is a decision point, not a byte-perfect firewall.
2. Size checks apply to observed download bytes. If a source has no progress totals, the byte threshold may not be measurable until later.
3. Pause/resume uses Unix process signals and works while the Termux session remains alive. It is not an Android background service.
4. Termux cannot reliably choose the active SIM/Wi-Fi connection, turn mobile data on, or guarantee Android network-change callbacks. The network-settings actions are shortcuts where Android exposes them. Reconnection is checked when the user asks to check again or starts a download.
5. “Remind me later”, reliable restoration notifications, system folder picker, Android share sheet, native media thumbnails/previews, and true background downloads require the later native Android app or additional Termux:API/Boot integration. This build does not silently schedule background work.
6. Background-download, auto-start-queue and pause-on-network-change settings are stored as owner preferences, but their full enforcement is deferred. V2.2 always runs downloads in the foreground; queues run only when selected.
7. Thumbnail is stored as a source-provided thumbnail reference URL, not downloaded as an image. There is no built-in metadata editor or media-content fingerprint, so same-media/different-URL and same-filename/different-media detection are not yet implemented.
8. Duplicate detection is exact URL based. It lists previous records and lets the owner choose download again or cancel; preview/play and a full per-record action browser remain future work.
9. “Delete incomplete temp data” removes this job's temporary working directory. It does not delete unrelated files or a previously completed media file.
10. No real media downloads are run by the included tests. The user should test first with a small, authorised media item and a conservative size limit.

## Data locations

- Engine: `~/ult-dl/ult_dl.py`
- App settings/history: `~/.ult-dl/config.json`, `~/.ult-dl/history.sqlite3`
- Queues: `~/.ult-dl/queue/videos.txt`, `audios.txt`
- Failed URLs: `~/.ult-dl/failed/videos.txt`, `audios.txt`
- Logs/temp/archive: `~/.ult-dl/logs/`, `tmp/`, `video-archive.txt`, `audio-archive.txt`
- Default media destinations: `~/storage/Movies/work_video` and `~/storage/Movies/work_audio`

## Rollback

The installer makes a timestamped backup in `~/ult-dl/backup/`. To restore the prior Python engine, copy the backed-up `ult_dl.py` over `~/ult-dl/ult_dl.py`. The legacy `~/ult-dl/ult-dl.sh` is not removed. Do not restore an old database over the new one unless you intentionally want to roll back its added metadata columns.
