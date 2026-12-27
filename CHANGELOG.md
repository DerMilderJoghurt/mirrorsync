# Changelog

Version numbers follow [SemVer](https://semver.org/): MAJOR.MINOR.PATCH
(MAJOR = incompatible change, MINOR = new feature, PATCH = bug fix).

## 1.64.1 – 2026-12-27
**Security: checking language files (code scanning)**
- **Fixed:** a specially crafted language file could keep MirrorSync busy for about ten seconds per upload. Only users with the
  permission to upload language files were able to do that. Such files are now checked in about a second at most.
- **Hardened:** language files can only be written and deleted directly in `config/languages`, checked a second time right before
  access. Processing the page templates can no longer get stuck on an unclosed tag.
- Nothing changes for existing language files and translations.

## 1.64.0 – 2026-12-27
**Languages: own page, own language files, date and time notation**
- **Settings → Language:** default language for everyone, optionally "as in the browser", and the notation of date and time with
  an example (e.g. 27.12.2026, 27/12/2026, 12/27/2026 or 2026-12-27, 24 or 12 hours).
- **My account:** every user chooses language, date and time. The browser remembers the choice made on the login page.
- **Language files without a new image:** download, change and upload any language, or start a new one from an empty template.
  The table shows origin, progress in percent and the missing texts of each language. Files are stored in `config/languages`
  and are part of the backup.
- **Check on upload:** placeholders and HTML must be the same as in the original, otherwise the text is rejected and listed.
- **Names are never translated:** a job called "Sicherung" keeps its name in every language, also inside messages.
- **Fixed:** more than 150 texts that still appeared in German in the other languages are now translated.
- **Changed:** without an own choice, the interface now shows dates to match the language (German 27.12.2026, Spanish, French and
  Italian 27/12/2026, English 2026-12-27). Logs, API and MCP keep their format; notifications only change if you choose a notation.
- **API and MCP:** `list_languages`, `list_missing_texts`, `get_language_file`, `upload_language`, `delete_language`; `set_language`
  and the user functions also know browser, `date_format` and `time_format`. New permission `system.languages`.
- **Tests** fail as soon as a new text is missing in one of the included languages.

## 1.63.0 – 2026-12-27
**Connect AI programs securely, lean MCP server, more convenient tables**
- **Sign in instead of copying a key (OAuth):** in the AI program just enter the address `…/mcp`, sign in with 2FA or a
  passkey, choose a role and allow. Connected programs are listed under Settings → **AI programs (MCP)** and under "My account"
  and can be disconnected there immediately. They never get more permissions than the user. API keys still work.
- **API key with and without "Bearer":** `Authorization: Bearer msk_…`, `Authorization: msk_…` and `X-API-Key: msk_…` work.
- **Lean MCP server:** 14 tools with search instead of more than 200 separate ones. Every change, start and deletion first comes
  as a plan with before and after (`plan_change`) and only runs after a yes (`execute_change`). **Please note:** fixed workflows
  that call e.g. `run_job` directly via MCP must be changed, preferably to the REST API (unchanged).
- **Blocked over MCP:** creating or changing API keys and webhooks, downloading or importing backups. Users, roles, groups,
  access, security and custom commands in jobs can be viewed, but only changed after turning on a switch (default: off).
  The REST API is not affected.
- **Guides** for Claude, ChatGPT, Gemini and 10 other programs and a list with reasons of **what is not possible via API and
  MCP** (also `GET /api/v1/mcp/limits`).
- **Tables:** filter per column, move columns with the mouse or by button, change their width. The browser remembers the order.
  While filtered, only what is visible stays selected.
- **Unsaved changes:** notice with Save, Show me and Discard, and a question when leaving the page.
- **Middle mouse button** opens clickable rows, calendar entries and folders in the file browser in a new tab, like Ctrl +
  left click.
- **Security:** access keys that rclone does not mark as a password (e.g. `secret_access_key` for S3) are now also hidden in
  the view of all entries of a storage location, in the interface and in the API.
- **Tests:** the folder `tests/` contains automatic tests for sign-in, MCP server and blocks.

## 1.62.6 – 2026-12-24
**Components updated (Dependabot), no new features**
- **apscheduler** (schedules) 3.11.3 → 3.11.4: bug fixes, mainly around the switch to and from daylight saving time.

## 1.62.5 – 2026-12-22
**Security: results of the CodeQL scan, update recommended**
- **Snapshots (restic):** paths are now strictly checked when browsing and downloading.
- **Additional options (rclone, rsync, restic):** options that can start commands or affect other files may now only be
  entered with the "Scripts" permission. The usual options (speed, time limits, comparison, filters, log) work as before.
  Saved options are kept and continue to work. The same applies to the rclone short form `:type,option=value:` as source
  or destination.
- **Scripts via SSH:** MirrorSync remembers the server's key on the first connection and checks it from then on. After
  reinstalling the server, open and save the storage location. With `known_hosts_file = none` in the storage location the
  connection is still made, and a change is noted in the log.
- **FreeFileSync import, size filter and environments:** unusually long input can no longer slow MirrorSync down.
- **Components:** webauthn (passkeys) 3.0.1 → 3.1.0.

## 1.62.4 – 2026-12-19
**Bug fix: Home Assistant (MQTT)**
- **A deleted environment stayed in Home Assistant.** MirrorSync now resends the Home Assistant discovery as soon as an
  environment, job or job group is added, renamed or deleted (within a few seconds, no restart). Deleted ones disappear
  from Home Assistant.
- **Leftovers are cleaned up:** When connecting to the broker, MirrorSync checks which of its entries are still stored
  there and removes all that no longer exist (including ones deleted before a restart or an older update).

## 1.62.3 – 2026-12-18
**Components updated (Dependabot), no functional changes**
- **Build**: github/codeql-action/upload-sarif 4.39.6 → 4.39.7 (security scan).

## 1.62.2 – 2026-12-17
**Security updates in the image, no functional changes**
- **sqlite** 3.54.1-r0 → 3.54.1-r1 (CVE-2026-119586, command execution via `.recover`). The image again pulls all
  current Alpine packages during the build.
- **rclone 1.76.1 is now built from source**, with golang.org/x/net 0.64.0 instead of 0.62.0 (CVE-2026-97044 overlong
  Unicode hostnames, CVE-2026-97047 very large number of HTTP trailers). Same rclone source and version, only the Go
  networking library is newer. As soon as an official rclone release includes it, rclone will come from the official
  image again.

## 1.62.1 – 2026-12-14
**Components updated (Dependabot), no functional changes**
- **Apprise** 2.3.0 → 2.4.0 (notifications): more than 200 services, new ones such as CallMeBot, WAHA and printers via IPP/CUPS, more reliable attachments and rate-limit handling.
- **Android app**: Gradle 9.9.3 → 9.9.4.
- **Build**: github/codeql-action/upload-sarif 4.39.5 → 4.39.6 (security scan).

## 1.62.0 – 2026-12-08
**Emergency sheet, “Please note”, coloured tags and app via QR code**

Jobs and storage
- **Job notes extended:** besides the **note** (what the job is for) there is now the hint **⚠️ Please note** (e.g.
  “switch on the target drive first”). It is shown in yellow in the log and at the top of the form, as ⚠️ in the job list
  and on the emergency sheet. Optionally **confirm before every manual start**: clicking Start shows the hint and asks
  (schedules and the API start without asking).
- **Tags and note for storage locations:** new section when editing a storage location. The storage list shows tags and
  note (📝) and can be filtered by tag.
- **Coloured tags:** every tag has the same colour everywhere (job list, storage, filters). Without a choice it
  automatically gets a fixed colour; set your own under Settings → System → **🏷 Tags and colours** or via 🎨 next to the
  tag filters. Ten colours, shared by jobs and storage locations.

Emergency sheet
- **🆘 Emergency sheet (PDF):** a recovery guide to get to the data without MirrorSync. Under Settings → System →
  Emergency sheet (choose jobs) or in the log of a job (only that job).
- Per job: type (mirror, two-way, encrypted, rsync, restic), note and hint, source, target, additional targets, last
  successful run and the steps to access it: Windows Explorer (`\\server\share`), macOS Finder, SFTP program (WinSCP,
  FileZilla, Cyberduck), WebDAV address or rclone (`rclone copy … -P`). For encrypted targets the ready-made rclone crypt
  commands, for restic `snapshots`, `restore` and `mount`, with versioning the `.versions` folder.
- Per storage location: protocol, address, port, user, start directory, note and an `rclone config create` command to
  set it up again.
- **No passwords on the sheet**, only blank lines to fill in by hand (can be turned off). Creating it is logged in the
  audit log.

App via QR code
- New page **My account → 📱 Connect app** with a QR code (`mirrorsync://connect?url=…`). The Android app now has
  **Scan QR code** (on first start and under Server and notifications) and also opens such links from the camera app. It
  asks before connecting.
- With permission `system.api` you can create a QR code with a **new API key** for notifications (role selectable,
  default Read only). It is shown only once.

Permissions, API, MCP
- New permissions `jobs.tags` (set tag colours) and `jobs.emergency` (download the emergency sheet); the Operator
  template gets both.
- API and MCP: `list_tags`, `update_tag_colors`, `get_emergency_sheet` (PDF or base64), `get_app_connect`.
  `create_job`/`update_job` know `caution` and `caution_confirm`, `get_remote`/`list_remotes`/`create_remote`/
  `update_remote` know `tags` and `note`.
- Help entries, settings search and translations (de, es, fr, it).

## 1.61.4 – 2026-12-08
**Status page without login and run forecast**

- New **status page without login** (Settings → Monitoring → **🚦 Status page**): a read-only page for embedding in
  Home Assistant (“Webpage” card) or as a kiosk on a tablet. At the top the overall traffic light (OK, warning, error,
  running, off), below one tile per job with traffic light, last run (time, result, error count, amount, duration), next
  run and forecast. For running jobs a progress bar, speed and time left. At the bottom the reachability of the storage
  locations (latest value from storage health, maintenance windows).
- The page has no buttons and shows no paths, credentials or error messages. It reloads itself (adjustable, default
  30 s) and shows “No connection” when MirrorSync does not answer.
- Access via a secret link `/status/<token>` that you can renew at any time (the old one then stops working). Optionally
  only from your own network (off by default), only selected jobs, own heading, light/dark, language. Append
  `?theme=dark`, `?compact=1`, `?lang=de`. The same data as JSON at `/status/<token>.json`.
- Embedding in an iframe follows **Login and security → Embedding (iframe)**; the settings page shows whether the Home
  Assistant address is entered and a ready-made card to copy.
- **Run forecast:** from the last up to 10 successful real runs, MirrorSync estimates how long the next run will take and
  how much will be transferred (median with the usual range, confidence, hint after an unusually long gap). Shown in the
  job log (🔮), on the start button in the job list, in the live graph, on the status page and as a line at the start of
  every run log. Display only, it controls nothing.
- New permission `system.statuspage`. API and MCP: `get_status_page`, `update_status_page`, `renew_status_page_link`,
  `get_status_page_data`, `get_run_forecast`. Help entries and translations (en, es, fr, it).

## 1.61.3 – 2026-12-07
**Open the live graph straight from the log**

- While a job is running, the log shows the **📈 Live** button next to **Stop**. It opens the live graph of the run
  (data and items over time, speed, time left, pause, “When done”) like in FreeFileSync.
- The same button appears in the history on the row of the running run and in the **Full log with filter** view while
  the run is in progress. Permission `jobs.logs`.
- API and MCP: `job_log` and `get_run_log_tail` return `live_view` (link to the live graph while the run is in progress).
  Help entry “Open the live graph from the log”, translations (en, es, fr, it).

## 1.61.2 – 2026-12-07
**Edit storage location: button bar at the bottom**

- In the storage location form, the **🛠 Maintenance window** section now sits above the button bar. **Save**,
  **🔌 Save and test connection**, **🔍 Test only, do not save** and **Cancel** are at the very bottom.

## 1.61.1 – 2026-12-06
**Start directory for storage locations**

- New optional field **Start directory** when creating or editing a storage location, e.g. `share` on a Synology via
  SFTP or `volume1/data`. **📂 Browse** opens a folder browser with the credentials just entered, so it also works
  before saving (permission `remotes.browse`).
- **📂 Browse** in jobs (source, destination) and the **file browser** start in this folder. Folders above it can
  still be reached. Empty = top level as before.
- Existing storage locations and jobs do not change: paths in jobs stay complete.
- The storage list shows the start directory; changes are recorded in the audit log.
- API and MCP: `start_dir` in `get_remote`, `list_remotes`, `create_remote`, `update_remote` and in the file browser
  locations. Help entry "Start directory", translations (en, es, fr, it).

## 1.61.0 – 2026-12-06
**Big feature release: bell, live graph, insights, notification rules, rsync and restic**

Jobs and programs
- **Type and program when creating a job**: mirror, two-way sync or new **backup with versions**. Below it the program:
  rclone, **rsync over SSH** (transfers only changed parts, resumes interrupted transfers; local and SFTP) or **restic**
  (encrypted snapshots, repository on any storage location via rclone). "Automatic" picks a fitting one. Anything a
  program can't do is greyed out. **🔎 Check destination** tests SSH/rsync or repository and password. Live graph, log,
  bell, verify run and restore test work with all programs.
- **🗄 Snapshots** for restic: list with dates, browse, download files, restore snapshots/folders/files. Retention via
  `restic forget --prune`. The repository password is stored obscured and never returned by the API. The image now
  ships rsync, openssh-client, sshpass and restic (Windows: rclone only).
- **Tiered retention** (day/week/month/year), **self-healing** on repeated timeouts, **priorities** in the queue
  (⤒ ▲ ▼ ⤓), **start conditions** (destination reachable, only in a specific network/VPN, otherwise retry later),
  **lock** against simultaneous runs on the same destination, **pause on battery**, **final actions** (put the
  destination to sleep/shut it down), **maintenance windows per storage location**, **job templates**, **file filter
  tester**, **import** from rsync commands/crontab, Syncthing and Duplicati.
- **Common rclone extra options as checkboxes** with explanations (e.g. `--timeout`, `--multi-thread-streams 0`).

Display
- **Live graph** like FreeFileSync: data and item curves with projection, speed, time left, files being transferred,
  pause/stop and "when done".
- **Log**: current file with ▶, selectable line count (10 to 1000 or all), filter "only files being transferred".
- New sidebar entry **Insights**: event timeline, diagram (sources, jobs, chains, groups, destinations), storage health,
  file search, folder sizes as a treemap, clean-up. Per job **📉 Trends** with curves and storage forecast.
  **Favorites** at the top of the dashboard, **mobile quick view** `/quick`.

Notifications
- **🔔 Bell** next to "Tasks": all notifications (runs, warnings, sign-ins, updates, backups …), read/deleted per user.
  In **Home Assistant** as sensor "Unread notifications" plus button "All read".
- **If/Then/Where rules**, global and per job (job before global): event, run type, numbers (errors, deleted, copied,
  GB, duration), time/weekdays, X errors in a row, recovered after error, job/group/destination; then send, don't send
  or add to the morning summary, at most every X minutes; channels. Test "Would it have fired on the last run?". Plus,
  globally and per job: notify for dry runs yes/no.
- **Morning summary** of night runs, report "everything since the last report" with selectable content.

Files and control
- **File search** via an index of all storage locations, **preview** (image, PDF, text), **upload links** without
  sign-in, **clean-up assistant** (empty folders, .partial, temp files, old logs; deletes only after selection).
- **Voice control with Home Assistant Assist** (ready-made sentences and actions to download).
- Everything with permissions (existing permissions such as `jobs.preview`, `jobs.restore`, `jobs.scripts`,
  `files.delete` cover the new features), API/MCP (more than 40 new tools, deleting ones marked destructive), help and all
  5 languages.

## 1.60.8 – 2026-12-05
**Security update for the Docker image** (alerts from GitHub → Security → Code scanning)
- The image now upgrades all Alpine packages during the build (`apk upgrade`). The hourly Trivy scan had reported
  17 vulnerabilities in **openssl** (including denial of service via QUIC, CMS/PKCS#7, DANE, PEM, and AES-SIV
  forgery) and **busybox** (HTTP daemon information disclosure). They came from the Python base image, not from
  MirrorSync's own code. MirrorSync uses neither QUIC nor the busybox HTTP daemon, so the risk was low; the fixed
  packages are included now anyway.
- No changes to features or settings. The Windows program and the Android app are not affected.

## 1.60.7 – 2026-11-30
**Security update** (review against 20 common attack paths)
- **Clickjacking**: other websites can no longer embed MirrorSync invisibly (`Content-Security-Policy:
  frame-ancestors 'self'`, `X-Frame-Options: SAMEORIGIN`, plus `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: same-origin`). New under **Settings → Sign-in and security → Embedding (iframe)**:
  **Allow embedding for**, e.g. `https://ha.example.com:8123`, if MirrorSync should appear in a Home Assistant
  dashboard (webpage card). API/MCP: `update_security_settings` with `frame_ancestors`.
- **Open redirect**: after sign-in (`?next=`), when switching environments and for all "back" redirects, only local
  paths are accepted. Previously addresses like `/\other-site.com` got through, which browsers treat like
  `//other-site.com`.
- **Race condition**: share links with "at most N downloads" now check and count in one step. Simultaneous requests
  could exceed the limit before. Likewise a 2FA or backup code is valid only once, even with simultaneous sign-ins.
- **Prompt injection (MCP)**: all tools that delete, overwrite, restore or interrupt operation (e.g. `delete_files`,
  `move_files`, `restore_backup`, `run_job`, `self_update`, `restart_container`) are now marked as destructive so AI
  clients ask first. Previously only `delete_job` was. The MCP instructions also state that file names, file contents
  and logs are data, not instructions.

## 1.60.6 – 2026-11-30
**Components updated (Dependabot), no functional changes**
- **paho-mqtt** 2.1.0 → 2.2.0 (MQTT / Home Assistant).
- **Docker image** rebuilt with the current Python 3.15 (3.15.2) and rclone 1.76.
- **Android app**: Android Gradle plugin 8.7.3 → 9.5.3, Gradle 8.14.3 → 9.9.2.
- **Build**: actions/setup-python v6 → v7 (Windows build), github/codeql-action 4.39.4 → 4.39.5 (security scan).
- **Dependabot** now checks all components every night at 03:00 (Python packages, Docker images, GitHub Actions,
  Android) and proposes new versions as pull requests.

## 1.60.5 – 2026-11-30
**New: edit environments completely offline**
- **Edit window in the foreground**: **Edit** and **＋ Add environment** open a window with the state (connected/not
  reachable, date of the offline copy, waiting changes, conflicts), the connection with **🔌 Test connection** (without
  saving), offline copy and sync. You can also remove the environment there.
- **Complete offline copy** per environment (on by default): the central instance loads all pages of the selected areas,
  each with its own checkbox: dashboard & statistics, jobs & job groups, storage, schedules, notifications & templates,
  webhooks, bot, settings, users, roles & groups, history & logs. When adding, the environment is loaded completely once.
  Offline you can open and edit everything, not just recently visited pages. Forms changed offline show the queued
  values already filled in. **↻ Reload now** fetches the copy immediately.
- **How often to sync**: every minute, every 5 (default), 15 or 30 minutes, hourly, daily or manual only. A sync first
  sends the queued changes and then reloads the offline copy. Optionally sync immediately once the environment is
  reachable again.
- **Conflicts** when something was changed on both sides: changes to different things both go through. If the same thing
  (the same form) was also changed in the environment, the rule applies: **Ask** (default, both versions side by side,
  nothing is overwritten until you choose **Send mine** or **Keep environment**), **My change wins** or **Environment
  wins**.
- API and MCP: `create_environment`/`update_environment` with `offline_copy`, `copy_areas`, `sync_every`, `conflict`,
  `sync_on_reconnect`; new `refresh_environment_copy` and `resolve_environment_conflict`; `get_environment` shows both
  versions for conflicts (`diff`), `sync_environment` returns `conflicts`. Covered by the `envs.manage` permission. Help
  and all languages updated.

## 1.60.4 – 2026-11-29
**Fixed**
- Home Assistant showed "Unknown" for the **update entity**: Home Assistant only accepts certain fields in the update
  message and discarded the whole message. Extra details (update available, last check, install possible, automatic
  updates) are now in their own topic `<base>/update/info` and show up as attributes.

**New**
- **Update button in Home Assistant** with a changing label: "No update available" (press = check for updates) or
  "Update now" (press = install). Without the Docker socket or without the "Updates" command area it reads "Update
  available" and only checks. Via MQTT: `<base>/update/set` with `smart`.
- **Update automatically** (Settings → Updates): besides the time you can now choose the **weekdays**.
- API and MCP: `update_update_settings` with `selfupdate_days` (0 = Monday to 6 = Sunday), `get_self_update` returns
  `days`. Help and all languages updated.

## 1.60.3 – 2026-11-29
**New: control MirrorSync from Home Assistant (MQTT)**
- **Update entity** in Home Assistant with installed and latest version, release link and summary, a **Check for updates**
  button and **Install** (Docker with the Docker socket mounted, Windows via the matching release package). Home Assistant
  shows "installing" while the update runs.
- **Per job** new buttons **Verify**, **Restore test**, **Retry failed targets** (with several targets), **Approve deletion
  warning** and **Dismiss**, plus a **Paused** switch (pause/resume).
- **Job groups**: start, dry run and stop, "running" sensor with current job and progress.
- **System**: **Restart** and **Run backup now** buttons, a **Bandwidth limit** switch (off = all limits suspended for the
  time being, from the next run) and, as before, **Maintenance mode**.
- **New sensors**: speed (MB/s), time remaining, errors of the last run, free space at the target (GB and %, measured in
  the background, interval adjustable), problem (health check) per job and overall, open deletion warnings, version,
  queue, and **online** plus version per environment.
- **Allow command areas individually** (Settings → MQTT): jobs, deletion warnings, updates, system. Buttons that are not
  allowed disappear from Home Assistant. Every command is in the audit log as "MQTT", the last one is shown on the page.
- Settings → Network: **Suspend limit for now**.
- API and MCP: `get_mqtt` returns `commands` and `last_command`, `update_mqtt` accepts `cmd_jobs`, `cmd_approve`,
  `cmd_update`, `cmd_system`, `space` and `space_interval`; `get_bandwidth`/`set_bandwidth` with `off`. Help and all
  languages updated.

## 1.60.2 – 2026-11-29
**New**
- **Password policy** (Settings → Sign-in and security): minimum length (8 to 128 characters) and minimum number of
  **uppercase letters**, **lowercase letters**, **digits** and **special characters**. Applies when creating users, during
  initial setup and on every password change, also via the API; existing passwords stay valid. Every password field shows
  what is required, and an error message names exactly what is missing.
- **Default environment** (Environments): an environment (or this instance) is opened right after every sign-in, marked
  **★ Default** in the list.
- API and MCP: `update_security_settings` with `pw_min_len`, `pw_min_upper`, `pw_min_lower`, `pw_min_digit`,
  `pw_min_special`; `set_default_environment`, `list_environments` returns `default`. Help and all languages updated.

**Fixed**
- In an environment, the “New in MirrorSync” window opened again on every click in the menu. When an instance is
  operated through the central instance, it no longer appears (the central instance shows its own once).

## 1.60.1 – 2026-11-29
**Fixed (Windows)**
- **Restart** (tray icon and web interface) failed in both Windows variants with the message “The file "\\" could not
  be found”. MirrorSync now restarts itself directly; the new instance waits until the old one has exited.
- **Reachable on the network** and **Port** now apply right after saving, without restarting MirrorSync. The page then
  reloads at the new address. If the new port is in use, MirrorSync keeps running on the previous one and shows a message.
- **Reachable at** now shows the real addresses instead of `http://0.0.0.0:8080`: `http://localhost:8080` and, on the
  network, every IP address of the PC (e.g. `http://192.168.1.20:8080`), clickable and copyable. When set to “this PC
  only”, it shows the address it would have on the network. The network address is also in the tray icon tooltip.
- API and MCP: `get_windows_settings` additionally returns `urls` (addresses with `scope` local or lan),
  `update_windows_settings` switches network and port without a restart. Help (Windows) updated.

## 1.60.0 – 2026-11-29
**Windows version (new): installer or portable**
- MirrorSync is now also available as a **Windows program**, in two variants. Python and **rclone.exe** are included in
  both. The interface opens in the browser and a **tray icon** appears at the bottom right (Open, Settings, Restart,
  Quit).
  - **Installer** `MirrorSync-1.60.0-windows-installer.exe`: **a single exe** that contains everything. Choose the
    language (German, English, Spanish, French, Italian), confirm the folder, done. Installs **for all users** to
    `C:\Program Files\MirrorSync` (Windows asks for admin rights), with a **Start menu entry** (also console and
    uninstall), optional **desktop icon** and **Start with Windows** for all users. At the end: "Start MirrorSync now".
  - **Portable** `MirrorSync-1.60.0-windows-portable.zip`: extract into any folder (e.g. `C:\MirrorSync` or a USB
    stick) and start **MirrorSync.exe**, nothing is installed. Data is stored in the `data` subfolder next to the exe.
- Installed: settings, jobs and logs are stored **for the whole PC** in `C:\ProgramData\MirrorSync`; every user sees
  the same jobs. MirrorSync runs only once per PC: if a second user starts it, only the interface of the running
  instance opens. Running the installer of a newer version updates the installation; silently with `/S`, desktop icon
  and autostart are kept.
- **Uninstall** via Windows Settings → Apps → MirrorSync: stops MirrorSync, removes program, shortcuts and autostart
  and asks whether to delete the data as well (default: keep).
- Local folders as drive paths (e.g. `C:/Users/…`), browsing shows the drives.
- New page **Settings → Windows**: variant (installed, portable), start with Windows, open browser, reachable on the
  network (default: this PC only), port.
- **Self-update** on Windows too: portable downloads the ZIP of the latest release and replaces the program files,
  installed downloads the installer and installs it silently (Windows asks for admin rights once). MirrorSync then
  restarts, on error the old version. **Restart** restarts MirrorSync.exe.
- The files are not signed: SmartScreen warns on first start ("More info" → "Run anyway").

**Environments: manage further MirrorSync instances**
- This instance becomes the **central** one for further MirrorSync installations (Docker or Windows). Manage them via
  the new **Environments** item in the sidebar (and the mobile bar) or under **Settings → Environments**. Switch in the
  sidebar (**🌐 Environment**) or in the bar at the top, then operate the complete interface of the environment. A
  **number** on the item shows environments that are unreachable, refused or have failed changes.
- Connection via an API key of the other instance with the new option **"A central instance may operate the web
  interface with this key"**. The key's permissions apply there, its audit log shows "Central (name, user)".
- **Unreachable?** The central instance shows the pages loaded last ("as of …") and **queues changes**. They are
  transferred automatically in the right order at the next contact (checked every minute). Start, test and browse
  only work with a connection.
- Per environment: state, version, **pending** and **failed** changes with the environment's message, **↻ Sync**,
  **Edit**, **Retry**, **Discard**, **Remove**.
- New permissions `envs.view` (view, switch) and `envs.manage` (manage).

**Updates first on program start**
- Settings → Updates → **On program start**: **Start jobs immediately**, **Check for updates first** (default) or
  **Check for and install updates first**. Schedules start only after the check, when installing after the restart
  with the new version. Maximum waiting time adjustable (30 to 1800 seconds).
- If an update fails, jobs start with the previous version; the same version is not retried for 6 hours. Notice at
  the top of every page while the check is running.

**Fixed**
- Address fields (`type=url`, `search`, `tel`) were white default inputs and now match the design.

**API and MCP**
- New tools: `list_environments`, `get_environment`, `create_environment`, `update_environment`,
  `delete_environment`, `sync_environment`, `discard_environment_changes`, `retry_environment_changes`,
  `call_environment` (REST call to an environment, queued when offline), `get_startup_check`, `update_startup_check`,
  `get_windows_settings` (with `edition`), `update_windows_settings` (Windows only).
- API keys: new field `central`. `status` returns `platform` (docker, windows, linux) and `windows_edition`.

**Build and release**
- `windows/build_windows.py` builds both Windows variants (also on Linux; installer with NSIS:
  `windows/installer.nsi`, `apt install nsis`; `--no-installer` = ZIP only). `.github/workflows/windows.yml` is a ready
  GitHub workflow that attaches both files to every release.
- **New file names in the release**, the purpose is in the name: `MirrorSync-1.60.0-docker.zip`,
  `MirrorSync-1.60.0-android.apk`, `MirrorSync-1.60.0-windows-installer.exe`, `MirrorSync-1.60.0-windows-portable.zip`.

## 1.59.0 – 2026-11-28
**Multiple destinations (extends 1.58.0)**
- Extra destinations are now added with **＋ Add destination**, each with **Browse** like source and destination
  (instead of a text list).
- Per destination: own checkbox **Copy the source folder itself** (a folder with the source's name is created in the
  destination), **on/off** without deleting, **own filters** in addition to the job's, optional name and **⧉ Copy**.
- Order by **dragging** (or ↑ ↓); choose **one after another or at the same time**.
- **Status per destination** in the overview and the log (✓/✗); **↻ Only failed destinations** restarts exactly the
  destinations that failed in the last run.
- Existing jobs with the text list from 1.58.0 are converted automatically.

**Job groups**
- New page **🗂 Groups** (overview): several jobs with a shared start, e.g. “All photos”. One after another (optionally
  stopping on error) or at once, as a dry run, with their own schedule. Start buttons above the job list. New permission
  `jobs.groups` (template role Operator has it).

**Schedulable restore test**
- New setting **on its own schedule**: daily, weekly, monthly, quarterly, half-yearly or yearly, with time and weekday or
  day of month (for longer intervals from a start month). Runs independently of mirroring.
- **Which files**: random from the whole destination or from a **specific folder** (random or all files in it).
- **Notification** for the test: like the job, never, only on error, on warning and error, or always.

**Planning and setup**
- **📆 Week view** on the Schedules page: all fixed start times as a calendar; drag entries to another time or day.
- **Deletion preview when saving**: if a change to source, destination or filters would delete files in the destination,
  MirrorSync shows the list with count and size first (can be turned off under Settings → General → Runs). Previously
  this was only in the folder structure preview.
- **Setup wizard** for new installations: storage, first job, notification, dry run.

**Integrations**
- **Start webhooks** (Settings → Webhooks): secret address per job or group to start it from Home Assistant, n8n,
  Node-RED or curl, without an API key. POST starts it (or dry run, verification, restore test, stop), GET returns the
  status. Permission `system.webhooks`.
- **Telegram and Discord bot** (Settings → Bot): start, stop and query jobs and groups via chat (`/status`, `/jobs`,
  `/run`, `/test`, `/stop`, `/groups`, `/rungroup`, `/queue`). Telegram needs no public address, Discord works as the
  slash command `/mirrorsync`. Only allowed chats and users. Previously Telegram could only notify. Permission
  `system.bot`.
- New settings group **Integrations** (MQTT, webhooks, bot).

**Storage history and backup**
- **📈 Storage history** (log → Storage history): storage usage of every destination over time as a chart and table,
  measured manually, after every successful run, daily or weekly.
- **Automatic backup after every change**: in addition to the schedule, with a short delay (several changes result in
  one backup). Previously schedule only.
- **Copy on a destination**: every automatic backup is also uploaded to a storage (e.g. the NAS), with its own number to
  keep. Previously local in the container only.

**API and MCP**
- New tools: `list_job_groups`, `create_job_group`, `update_job_group`, `delete_job_group`, `run_job_group`,
  `stop_job_group`, `run_job_targets`, `preview_deletions`, `get_storage_history`, `measure_storage`, `list_webhooks`,
  `create_webhook`, `update_webhook`, `delete_webhook`, `get_bot`, `update_bot`.
- Job fields `extra_targets`, `dests_parallel`, `restore_every`, `restore_time`, `restore_weekday`, `restore_monthday`,
  `restore_month`, `restore_scope`, `restore_path`, `restore_folder_all`, `restore_notify`, `usage_track`;
  `update_autobackup` with `on_change`, `delay`, `remote`, `remote_keep`.

**Other**
- Help and all languages (English, Spanish, French, Italian) updated.
- Fixed: since 1.58.0 the log page had three duplicate scripts in its header.

## 1.58.0 – 2026-11-28
**Live log**
- The log of a running sync loads new lines without reloading the page. Checkbox **Auto-refresh**: when off, the log
  stays where it is instead of jumping away while you scroll up.
- When you scroll up, **⬇ Jump to bottom** appears with the number of new lines since the pause; one click jumps to the
  end and turns auto-refresh back on.
- **Search** with highlighting and “only matches”, selection **errors only**, **warnings only** or both; errors are red,
  warnings yellow. **Line wrap** can be toggled.
- **↓ .txt**: the whole log as a text file, even while the sync is running (current state), or only the lines shown.
- New log filter “Warnings” (GUI, API, MCP).

**Jobs**
- **Detect renames** (Behavior → Options): renamed or moved files are only renamed in the destination instead of being
  copied again (rclone `--track-renames`), by checksum or by size and modification time.
- **Size filter** (Filter tab): skip files smaller or larger than a limit (e.g. < 1 KB, > 4 GB).
- **One source, multiple destinations**: up to 10 further destinations mirrored in the same run after the main
  destination. The history shows the result per destination.
- **Tags** per job with a tag filter in the overview, **note** per job (overview, log, PDF, calendar).
- **Priority** (high, normal, low) and **queue**: Settings → General → Runs and calendar limits the number of
  simultaneous runs; further ones wait (status “waiting”) and start by priority.
- **Global maintenance mode**: pause all schedules, live runs, chains and retries with one click, for a duration, until
  a date (ends automatically) or until you end it. Banner with “End”. New page Settings → Maintenance mode, new
  permission `system.maintenance` (the template role Operator has it).
- **FreeFileSync import** (overview → 📥 Import): read `.ffs_batch` and `.ffs_gui`, replace Windows paths, check folder
  pairs and create them as jobs (comparison, excludes, size filter, versioning, two-way).

**Analysis**
- **Compare two runs**: key figures side by side and which files were copied, deleted, renamed or reported with an
  error only in one, only in the other or in both runs.
- **Run report as PDF** in the history and in every run.
- **♊ Find duplicate files** in source or destination (checksum, name and size, or size only) with the possible saving.

**File manager**
- **🖼 Thumbnails** and image view for JPG, PNG, GIF, WebP, AVIF and BMP (can be turned off, size limit).
- **🔗 Share links**: time-limited download link for a file, optionally with password and download limit, list with
  downloads and delete. New permission `files.share`, every download is in the audit log.

**Integrations**
- **MQTT for Home Assistant** (Settings → MQTT): status and progress of all jobs live, MQTT discovery creates the device
  “MirrorSync” with sensors, optional buttons to start, test and stop and a switch for maintenance mode. Connection
  test, TLS, user and password.
- **Calendar export (iCal)**: Schedules → 📅 Calendar (.ics) and a personal calendar subscription under My account
  (Outlook, Google, Apple). Follow-up jobs appear estimated after their predecessor.

**Settings, permissions, API/MCP, help, languages**
- New pages **Maintenance mode** (Maintenance group) and **MQTT** (Monitoring group); under General new sections
  **Image preview**, **Share links** and **Runs and calendar**. Everything can be found via the settings search.
- Backup: new parts “MQTT (Home Assistant)”, “File manager” and “Share links”.
- New API/MCP tools: `get_run_log_tail`, `compare_runs`, `get_run_report`, `find_duplicates`, `get_duplicates`,
  `import_ffs`, `get_maintenance`, `set_maintenance`, `get_queue`, `list_share_links`, `create_share_link`,
  `delete_share_link`, `get_calendar`, `get_mqtt`, `update_mqtt`, `test_mqtt`, `update_run_settings`. Jobs know
  `track_renames`, `min_size`, `max_size`, `extra_dests`, `tags`, `priority` and `note`; `run_job` reports `queued`.
- Help entries for all new features, all texts in English, Spanish, French and Italian.

## 1.57.0 – 2026-11-26
**Restore test**
- New under **Job → Check & protect**: after a successful run MirrorSync brings back a few random files from the
  destination (decrypted if the destination is encrypted) and compares them byte by byte with the source. That way you
  know the backup can really be restored in an emergency. Options: off, after every run, at most once a week or a
  month, number of files (default 5) and largest file (default 100 MB).
- If the test fails, the run becomes a failure and the notification is sent. The result shows in the history (♻), in
  health (`restore_test`), in the metrics (`mirrorsync_job_restore_test_ok`) and in the weekly report.
- In the log, **♻ Test restore** starts the test by hand at any time (permission `jobs.run`, API/MCP
  `restore_test_job`).

**Backup: tick every area separately**
- **Export**, **automatic backup** and **import/restore** have a checkbox per area: jobs, storages (rclone.conf),
  storage visibility, SSH keys and other files, users, groups, roles, API keys, IP and country rules, dashboards, the
  settings groups (notifications, weekly report, sign-in and security, updates and restart, automatic backup,
  bandwidth and data volume, log retention, monitoring, general), statistics, sign-in history, audit log and run logs.
  For example, take over only jobs and storages on a second instance.
- On import the preview shows the count per area in the file and now. **Replace** swaps only the ticked areas,
  **Add** only adds what is new (same ID or name stays, rclone.conf gets the new storages). A backup is still made
  automatically beforehand.
- Dashboards and statistics are now part of the backup; an import no longer wipes them.
- API/MCP: `export_backup`, `import_backup`, `restore_backup` and `update_autobackup` accept `parts`, import and
  restore also `mode` (replace or merge); `backup_overview` lists the areas.

**Storages**
- **🔍 Test only, do not save** when creating and editing: checks the connection with the entered data before
  anything is saved (permission `remotes.test`, API/MCP `probe_remote`).

**Updates**
- **Update now** is greyed out until **Check now** finds a new version. Users with only `system.update` may use
  “Check now”.

**Repo**
- GitHub templates for bug reports and feature requests (with version, install type and logs).

## 1.56.0 – 2026-11-26
**Settings re-sorted**
- New groups in the bar: **Maintenance** (updates, restart, logs), **Monitoring** and **Network** (bandwidth).
  **Sign-in and security** is its own page at the top of **Security**. **System → General** keeps language and file
  manager. Every page has its own address (e.g. `/settings/updates`); old links like `/settings/general#bw` jump to the
  new place automatically, and the search field finds everything in its new place.
- **Updates** tidied up: at the top the installed and latest version with **Check now** and **Update now** and the
  steps of an update, below "Check for updates" and "Update automatically" side by side, then **Container** (name,
  image, compose project, Docker socket), **History** of the last updates and old images.
- Users with only `system.update` or `system.restart` see the Updates or Restart page and can update or restart there,
  but cannot change any settings.

**Jobs**
- **Only this job**: if a job has follow-up jobs, a **▶ Only this** button appears next to "Start". It starts just this
  job; the chain does not continue afterwards (not even on a retry after an error).
- **Multi-select**: **☑ Select** shows checkboxes on the left (shift-click selects a range). For all ticked jobs: start,
  only this, dry run, verify, pause, resume, duplicate, open logs, remove. For **storages**: test, duplicate (as
  `<name>-kopie`), remove. Each action needs the same permission as for a single item.

**Audit log**
- More compact: one line per entry with time, user, area, action and a short summary (e.g. the changed fields). A click
  expands all details right below, plus "Expand all" and "Collapse all".

**Fixed**
- The template roles **Operator** and **Read only** could not be deleted, they came straight back. Now they stay
  deleted and can be restored under **Roles → Deleted templates**. Admin still cannot be deleted. A role still used by
  an API key can no longer be deleted.

**API and MCP**
- `run_job` or `POST /api/v1/jobs/<id>/run` with `only_this` (without follow-up jobs).
- New `bulk_jobs` (`POST /api/v1/jobs/bulk`) and `bulk_remotes` (`POST /api/v1/remotes/bulk`) for multi-select,
  `restore_role` and `list_deleted_role_templates` for deleted templates.
- Help and all texts in five languages.

## 1.55.0 – 2026-11-26
**Clearer settings**
- **Settings** with a bar on the left instead of ten tabs side by side, in four groups: **Users & permissions** (users,
  roles, groups), **Security** (access, API), **System** (general, notifications, backup) and **Personal** (my account,
  help). As before, only pages you have the permission for are shown. On phones the pages appear as swipeable buttons
  above the content.
- **Search field** for the settings: jumps straight to the matching setting (e.g. "2FA", "bandwidth", "passkeys"),
  expands its section and highlights it briefly; `/` jumps into the search field. Without a match it goes to the help.
- **General** split into expandable sections: Interface, Updates and restart, Monitoring, Logs, Sign-in and security,
  Performance. "Expand all" and "Collapse all"; the browser remembers which sections are open.

**Editing a job**
- **Tabs** instead of one long page: Basics, Filter, Behaviour, Verify & protect, Notifications, Advanced. Badges show
  where something is set ("3 rules", "2 active"), "Show all" shows everything one below the other. If a required
  field in another tab is missing, the form jumps there.
- **Summary** at the top: source → destination, start, recycle bin, verification, delete warning, encryption, time
  window.
- The **save bar** stays at the bottom while scrolling. New: **Save and test** saves and immediately starts a dry run
  (requires `jobs.run`).

**Editing storage**
- Split into **Connection**, **Credentials**, **Advanced options** and **Visible to**, fields in two columns.
- **Everything editable**: the **name can be changed**; jobs (source, destination, SSH host) and storages built on top
  of it (e.g. encryption) are updated too. Emptied fields are removed (the default then applies), a saved password
  can be **removed**.
- **All entries (rclone.conf)**: all saved entries as text, including those without their own field; passwords appear
  as `••••••` and are kept, new ones are stored obscured.
- Advanced options with **search** and "show set only"; **Save and test connection**.

**Other**
- **Messages** at the top of the page (e.g. "Job "rr" removed.") can be dismissed with **×**.
- API and MCP: new `GET /api/v1/settings/search` / `find_setting` (find a setting, with link); `update_remote` with
  `new_name`, `clear` and `raw`; `get_remote` returns `raw`. Help and all texts in five languages.

## 1.54.0 – 2026-11-26
**Help**
- New **Help** (tab "❓ Help" in the settings, button "❓ Help" in every job): explains everything you can set in
  MirrorSync, in 20 sections from the job (type, source and destination, start and time window, options, verify and
  protect, encryption, scripts) through storage locations, file manager, dashboard, notifications, general, access,
  users, roles and groups, my account and backup to the interface.
- **Search** across all entries with highlighted matches; the link `/help?q=…` keeps the search. From every settings
  page the tab jumps straight to the matching section.
- **Step-by-step guides** with copyable examples (filled in with your own address): connecting the API (key, curl,
  Swagger, n8n, Home Assistant `rest_command`), setting up MCP (Claude Desktop, Claude Code, Cursor and VS Code,
  `mcp-remote`, n8n "MCP Client Tool") and monitoring with Uptime Kuma, Home Assistant (RESTful sensor) and Prometheus
  via `/health/jobs` and `/metrics`.
- API and MCP: `GET /api/v1/help` and tool `get_help` with `q` (search) and `section`, so assistants can use the help
  too. All texts in five languages.

## 1.53.0 – 2026-11-26
**Encrypt the destination**
- Each job can now **encrypt its destination** (card "🔒 Encrypt destination"): MirrorSync sets up its own encrypted
  storage location (rclone crypt) on top of the destination. File contents are always encrypted, file and folder names
  either encrypted, only obfuscated or readable; optionally with a second password (salt). Anyone with access to server
  B only sees gibberish.
- Inside the encrypted storage location the data lives in the folder `data`, the trash in `data.versions`; the
  destination itself only shows encrypted names and contents. Trash, restore, preview and space usage work decrypted as usual.
- **Verification** through the encryption: if the storage supports checksums, MirrorSync compares real checksums via
  `rclone cryptcheck`, otherwise size and count.
- Clear warning when enabling: without the password the data is lost. The password has to be entered twice and its safe
  keeping confirmed. It is never shown or returned by the API and cannot be changed afterwards (it can optionally be
  checked when saving).
- Turning encryption off keeps the encrypted storage location (it then shows up under Storage locations) so the data
  stays readable. Duplicating keeps the key. Not available together with two-way sync.
- The overview marks affected jobs with "🔒 encrypted".
- New permission `jobs.encrypt` ("Set up or turn off destination encryption"), granted to Admin only by default.
- API and MCP: fields `encrypt`, `encrypt_password`, `encrypt_password_confirm`, `encrypt_ack`, `encrypt_names`,
  `encrypt_dirnames`, `encrypt_password2` (passwords write-only), read-only `encrypted`. All texts in five languages.

## 1.52.0 – 2026-11-25
**Safe mirroring**
- **Verification after the sync** (per job: off, after every run, daily or weekly): `rclone check` compares source and
  destination and shows in black and white whether both are 1:1 identical (size, checksum or automatic). Differences
  turn the run into an error, with a list in the log. The "🔎 Verify now" button in the log checks without mirroring.
- **Deletion warning:** if a run would delete more than X % of the files in the destination (e.g. 20 %, from a minimum
  count), it pauses and asks first ("Approval needed"). Protects against ransomware or an accidentally empty source.
  Approve or dismiss in the overview and the log, via API/MCP, with a notification.
- **Browse and restore the recycle bin:** search deleted and overwritten files from versioning by name or version,
  download them and restore them to source or destination with one click.
- **Check destination storage** before the run: is there enough free space (amount needed according to a dry run or a
  fixed minimum); warn or do not start at all, instead of failing halfway.
- **Retry automatically:** if a run fails (only on network problems or on any error), MirrorSync tries again after
  e.g. 5, 15 and 60 minutes and only notifies after that. Survives a restart.
- **Skip folders containing `.nosync`** (on for new jobs): the folder stays untouched in the destination instead of
  being deleted.
- **Snapshot at the destination** after every successful run: ZFS, Btrfs or a custom command, with "keep only the
  last N".
- **Scripts before and after the run** (e.g. stop a database), in the container or via SSH on an SFTP storage
  location, with time limit and environment variables. New permission "Scripts, snapshots and Wake-on-LAN".
- **Wake-on-LAN:** wake server B before the run, wait until it is reachable, and put it back to sleep via SSH
  afterwards.

**Monitoring**
- **Health check** `/health/jobs` (and `/health/jobs/<job>`) for Uptime Kuma or Home Assistant: HTTP 200 or 503,
  e.g. "1 jobs ok, last sync 5 minutes ago". Reports errors, overdue jobs, open deletion warnings and differences
  found by a verification. Plain text with `?format=text`.
- **Prometheus metrics** `/metrics`: runs, data volumes, duration, status, age of the last run, verifications,
  volume. Access with an API key (permission "monitoring") or allow access without login in the settings.
- **Statistics per month** (new menu item): runs, transferred data, errors, run time per month and job.
  **Monthly data cap** with a warning from X % and optionally pausing automatic runs.
- **Largest folders and files** of a job (source or destination) to click through, plus the folders and files
  transferred most often according to the logs.

**Notifications**
- **Weekly report** by email, webhook, Telegram or Apprise: runs, transferred data, errors. Days and time adjustable,
  "Send report now".
- **Quiet hours:** e.g. at night report only errors or nothing at all, with weekdays.
- **Test all channels** with one click.
- New events: deletion warning, low storage, data volume; verification result in the messages (`{pruefung}`).

**Interface**
- **Installable as an app (PWA)** on phone and PC, with an offline page.
- **"New in this version":** the changes are shown on the first login after an update.
- The **version number** at the bottom left leads to all release notes directly in MirrorSync.
- The **API page** (Swagger) follows light/dark mode and has its own switch.
- Everything also via REST API and MCP (e.g. `verify_job`, `approve_job`, `list_versions`, `restore_versions`,
  `get_health`, `get_stats`, `get_changelog`, `send_report`, `test_notify_all`), new permissions, all languages.

## 1.51.0 – 2026-11-24
**Dashboard**
- **Dashboard** at the top of the sidebar, refreshes every 5 seconds. **Tabs** like in a browser (add, rename, move,
  delete), each with its own tiles; saved per user or API key.
- **Arrange tiles freely:** drag or move with arrows, drag the bottom right corner to change width (1–12 columns) and
  height (1–24 rows). Smaller tiles move into free gaps automatically.
- **Building blocks:** every tile is a data source (overview, running jobs, jobs, runs, next starts, logins, audit
  log, disk space, system), a view and filters (jobs, status, test runs, period up to 365 days, metric, number of
  entries). Editor with live preview; the default tiles are templates and can be rebuilt.
- **Views:** number, number with trend (sparkline), list, bars, stacked bars per day, pie chart, gauge, line chart
  over time (count, data transferred, run duration …), calendar heatmap, run timeline with overlaps and status light.
  Only views that fit the data source are offered.
- The transferred data is stored per run ("Transferred" column); older runs are read from the log.

**Jobs and storage locations**
- **Time window per job:** start, end (also past midnight) and weekdays. Automatic starts outside are postponed, live
  rounds are skipped. At the end of the window: let it run, stop and continue in the next window, or stop until the
  next regular start.
- **Duplicate jobs and storage locations** ("⧉"); a duplicated job is switched off and has no history.
- **Change a storage location's protocol later** (e.g. SMB → SFTP); if it fails, the old state is restored.
- **Mirror without deleting:** option "Don't delete anything in the destination" (`rclone copy` instead of `sync`),
  also in the preview.

**System**
- **Restart the container:** by hand or on a schedule (time, weekdays; waits for running jobs). With the Docker socket
  via Docker, otherwise MirrorSync exits and Docker restarts it via `restart: unless-stopped`.
- **Old images:** after a self-update the old image is deleted (can be switched off), plus "Remove old images".
- **Interface:** Start button as tall as the other buttons, sidebar arrow centered on the edge, windows such as the
  audit details are modal. Sizes also in GB/TB.

**Permissions, API/MCP, languages**
- New permission `system.restart`; dashboard tiles need the permission of their data source (`jobs.view`,
  `users.view`, `system.audit`, `system.settings`). Time windows like the other job settings (`jobs.edit`).
- API/MCP: `get_dashboard`, `update_dashboard`, `duplicate_job`, `duplicate_remote`, `update_remote` with `type`,
  `no_delete`, `window`, `get_restart`, `restart_container`, `update_restart_settings`, `list_old_images`,
  `prune_images`, `selfupdate_prune`. Everything in the audit log, all 5 languages.

## 1.50.0 – 2026-11-23
- **Tasks window stays open.** While a job was running, the overview (and a job's pages and its live log) reloaded
  every 3 seconds and closed the "Tasks" window at the top right. Reloading now pauses while that window, a menu or
  a dialog is open or text is selected. The window also stays open when switching pages until you close it (✕,
  click outside or Esc).
- **How a change is detected, per job:** size and modification time (default), size only, checksum, or modification
  time with a tolerance in seconds (e.g. 2 for FAT/exFAT, 3600 after a daylight saving change). Replaces the
  "compare by checksum" checkbox (carried over). The preview uses the same setting.
- **Speed per job:** Gentle (2 parallel), Normal (4), Fast (8, with `--fast-list`), Very fast (16). For the file
  manager under Settings → General → File manager. There is deliberately no separate index database, because it
  only speeds up the comparison and could miss changes when outdated.
- API/MCP: `compare`, `compare_window`, `speed` on jobs (`checksum` stays as a deprecated switch), `compare` for
  `preview_job`, new `update_files_settings` and `files.speed` in `get_settings`. Permissions: like the other
  options (`jobs.edit`), file manager speed with `system.settings`. The audit log names the new fields. All 5
  languages.

## 1.49.0 – 2026-11-23
- **Files: overall progress for copy and move.** While a transfer runs, a card above the lists shows the progress
  across all entries: percent and bar, bytes "x of y", files "x of y", speed, time left and the current entry
  ("Entry 2 of 5"). The total size is determined first, until then it says "Determining total size …". With
  several transfers there is an extra "Total" row. The tasks window shows the same details. Before, the percentage
  only counted per entry.
- API/MCP `list_file_tasks` now returns `bytes_done`, `bytes_total`, `files_done`, `files_total`, `speed`, `eta`,
  `item`, `items` and `current`; `progress` is now the overall value. Permissions unchanged (`files.view` to view,
  `files.edit` or `files.delete` for transfers). All 5 languages.

## 1.48.0 – 2026-11-23
- **Test storage location: SFTP and FTP show the root folder.** "Test" now lists the folders in `/` for SFTP and FTP
  instead of the user's home folder (for `root` that only showed `.local` and `.ssh`). The message names the listed
  path. Paths in jobs stay unchanged. API/MCP `test_remote` returns the same. Permission `remotes.test` as before.
  All 5 languages.

## 1.47.0 – 2026-11-23
- **Preview: "Up" to the root folder.** In all preview browsers ("Result" and "Changes" window and the "Result in
  browser" page), "Up" or "⬆ .." now goes beyond the destination up to the root folder of the storage location.
  There you see the real folders as they are now; the way to the destination is marked ("→ to destination",
  "🎯 Job destination", folders that don't exist yet "will be created"), clicking leads back into the preview. Also
  needs the permission `remotes.browse`. API/MCP: `path` with `../` in `preview_job` and `preview_paths`
  (`status: outside`, `target: way/dest`).
- **Updates: "Save" and "Check now" separated.** "Save and check now" is gone; "Check now" checks right away without
  saving your input and sends the notification for a new version (if turned on). API/MCP `check_update` does the
  same and also returns `message`. Permission `system.settings`. All 5 languages.

## 1.46.0 – 2026-11-23
- **Open result in browser:** New button next to "Preview folder structure" (and in the preview window). It opens a
  page in a new tab that looks like **Files** (path bar, "Up", name, size with file count, modified, permissions)
  but shows the destination after the run, read-only. Anything that gets deleted is missing. "Mark changes" also
  shows new, will be updated and will be deleted. Permission `jobs.preview`.
- **Notification for a new version:** Under Settings → General → Updates you can turn on a message as soon as a new
  MirrorSync version is available, exactly once per version, optionally only via certain channels. Custom text
  under "Notification texts" (event "New MirrorSync version available"). API/MCP: `update_notify`,
  `update_notify_channels` in `update_update_settings`, `get_update` returns `notify`, `notify_channels`,
  `notified`. Permission `system.settings`, audit log and all 5 languages updated.

## 1.45.0 – 2026-11-23
- **Preview "✅ Result":** shows the destination exactly as it will look after the run, almost like the file
  browser (browsable folders, name, size, modified). Anything that gets deleted is no longer shown there. This is
  now the default view. The view with all markers is called "📂 Changes", the tree stays. API/MCP: `preview_job` and
  `preview_paths` with `result: true` (text, entries and tree without deleted items). Permission `jobs.preview` as
  before. All 5 languages.

## 1.44.0 – 2026-11-23
- **Browse the preview like in the file browser.** The folder structure preview now opens a view like the file
  browser: click folders, path bar and "⬆ .." to go back, columns name, change (new, will be updated, will be
  deleted, goes to A, with counters on folders), size and modified, search in the folder and "Show changes only".
  The previous tree view is still available via "🌳 Tree". API/MCP: `preview_job` and `preview_paths` can open a
  folder with `path` (`entries`) and return only changes with `only_changes`. Permission `jobs.preview` is now
  labelled "… view and browse". All 5 languages.

## 1.43.0 – 2026-11-23
- **Folder structure preview.** In a job, the new "🗂 Preview folder structure" button shows what the destination
  will look like after the next run: collapsible folder tree, every entry marked as new, will be updated, will be
  deleted or unchanged, with counters on folders. Uses the values in the form (even unsaved) and the same rules as
  the real run (selection, excludes, copy source folder itself, two-way). Copies and deletes nothing. New permission
  `jobs.preview` (admins and Operator), API/MCP `preview_job` and `preview_paths`, all 5 languages.

## 1.42.0 – 2026-11-23
- **Self-update via the Docker socket (optional).** If `/var/run/docker.sock` is mounted, there is an **"Update now"**
  button at the bottom left next to the update notice and under Settings → General → Self-update, optionally also
  **automatically once a day** from a set time. A short-lived helper container swaps the container for a new one
  with **identical settings** (name, ports, volumes, environment variables, networks with fixed IP/MAC, restart
  policy, labels incl. Docker Compose, so Compose, Dockhand and Portainer still recognise it). If the new version
  does not start, the old one runs again automatically (rollback). Without the socket everything is off. New
  permission `system.update`, audit entries "Update started / completed / failed", API/MCP `get_self_update`,
  `self_update`, `selfupdate_auto`/`selfupdate_time` in `update_update_settings`, all 5 languages. Security note in
  the README and compose file.
- `docker stop` now ends MirrorSync cleanly right away instead of killing it after 10 seconds.

## 1.41.0 – 2026-11-23
- **Require 2FA**, globally and per user. Under Settings → General → Sign-in and security: *Off (per user only)*,
  *For new users* or *For all users*. Under Users → Edit the “Require 2FA” checkbox. Affected users land on
  “My account” with the QR code after signing in and can do nothing else until 2FA is set up; afterwards only an
  admin can turn it off. The user list shows “Required, not set up yet”. API/MCP: `require_2fa_mode` in
  `update_security_settings`, `require_2fa` in `create_user`/`update_user`; `get_user` returns `require_2fa`,
  `must_2fa`, `totp_setup_pending`. Permissions: `system.settings` and `users.manage`. Audit log and all 5 languages
  updated.
- **Create notifications via the API and MCP:** new actions `setup_notification_channel`
  (`POST /api/v1/settings/notifications/channels/{channel}`, channels webhook, smtp, telegram, apprise with
  readable fields, append Apprise URLs with `add_urls`, optionally `test: true` right away) and
  `remove_notification_channel` (turn off, with `forget: true` also delete credentials). Permission `notify.edit`.
- The version number at the bottom left now links to the release notes on GitHub.
- Fixed: a small scrollbar appeared to the right of the tabs in the settings. The tabs can still be swiped on narrow
  screens, but without a visible bar.
- Audit log: readable names for more notification fields (e.g. Telegram chat ID, Webhook on).

## 1.40.1 – 2026-11-23
- **Fixed: update checkers kept reporting a pending update.** Until now every push to main rebuilt the image and
  pushed it as `:latest`, also for changes that do not affect the image (README, workflows, Android app,
  Dependabot). Each build also had a new build time and extra attestation data, so the image digest changed every
  time. Dockhand and similar tools compare that digest and therefore showed "update pending" although the version
  was the same. Now the image is only pushed when `app/VERSION` contains a version that is not in the registry
  yet, and builds are reproducible (build time = commit time, no provenance/SBOM manifests). A manual run of the
  workflow with "force" still rebuilds the current version.
- Base image is now `python:3.15-alpine` (Dependabot update).

## 1.40.0 – 2026-11-23
- **Android app** (new, folder `android/`): MirrorSync as an app on the phone. A thin wrapper around the web
  interface without browser bar, so every new feature is in the app right away. The APK is attached to each
  GitHub release (`mirrorsync-1.40.0.apk`).
  - On first start enter the server address (checked via `/health`), change it later via the back button,
    the error screen or a long press on the app icon.
  - Login, 2FA and "Stay signed in" work as in the browser; **passkeys** work in the app as well (see below).
  - **Notifications** about failed runs (optionally also successful/cancelled ones) with copied/deleted/errors;
    a tap opens the log. The app checks in the background every 15 minutes to 6 hours, using its login or an
    optional API key.
  - Downloads (logs, audit CSV, backup export) land in the Downloads folder, file upload for backup import works.
  - Light/dark design follows the web interface, plain HTTP in the home network and self-signed certificates
    (after a confirmation) are possible.
- Server: new public endpoint `/.well-known/assetlinks.json` (Digital Asset Links), so Android lets the app use
  the passkeys of your domain. Passkey sign-in accepts the app's origin in addition to the HTTPS address.
  Self-built APKs with an own signing key: add its SHA-256 fingerprint via `MIRRORSYNC_ANDROID_CERTS`.
- GitHub Actions: new workflow `android.yml` builds the APK; "Image and release" attaches it to the release
  (signed when the secrets `ANDROID_KEYSTORE_B64` and `ANDROID_KEYSTORE_PASSWORD` are set).

## 1.39.0 – 2026-11-23
- **Delete old logs** as its own section under Settings → General: pick a date, "Show count" shows how many runs
  in how many jobs started before that date, "Delete permanently now" (with confirmation) deletes them once,
  including their logs. Running jobs are not affected, the deletion is recorded in the audit log.
  API/MCP: `POST /logs/purge` (`purge_logs`) with `before` (YYYY-MM-DD) and `dry_run`, permission "general settings".
- The permanent rule "Only keep logs from this date" from 1.38.0 is removed in favour of this (including
  `log_keep_from` in the API). Runs per job (0 = unlimited) and age in days, weeks or months stay.

## 1.38.0 – 2026-11-23
- **More flexible log retention** (Settings → General → Keep logs):
  - "Runs per job to keep" now allows 0 = unlimited.
  - The age is entered as a number of days, weeks or months (a month = 30 days, 0 = unlimited).
  - New: "Only keep logs from this date". Older runs are deleted, empty = no date.
  - If several limits are set, whichever applies first wins. The newest run is always kept.
- API/MCP: `PATCH /settings/logs` (`update_log_settings`) with `log_keep_runs` 0–1000 and the new `log_keep_from`
  (`YYYY-MM-DD`). Changes are recorded in the audit log, all texts in 5 languages.

## 1.37.3 – 2026-11-23
- The hourly security scan now runs on the full hour.

## 1.37.2 – 2026-11-23
- The security scan of the published image (`:latest`) now runs once an hour instead of once a week, so new
  vulnerabilities show up under "Security" within an hour. The app itself is unchanged.

## 1.37.1 – 2026-11-23
- First Trivy scan: 5 findings (severity high), all in old copies of urllib3, msgpack and setuptools bundled with
  pip itself. MirrorSync does not use them, pip is only needed for the build. pip and setuptools are now removed
  from the image after the installation, which clears these findings. Operating system and rclone: no findings.

## 1.37.0 – 2026-11-23
- **Dependencies updated:** rclone 1.68 → 1.76, Python 3.12 → 3.14 (Alpine), Flask 3.0.3 → 3.1.3,
  APScheduler 3.10.4 → 3.11.3, tzdata 2024.2 → 2026.6, segno 1.6.1 → 1.6.6. Waitress, Apprise, webauthn and
  swagger-ui-bundle were already current. Mirroring, two-way sync, GUI, API, MCP, 2FA QR code and passkeys tested.
- **Automatic checks on GitHub:** Dependabot opens weekly pull requests for new versions of the Python packages,
  the base images and the GitHub Actions. Trivy scans every newly built image and, once a week, the current image
  for known vulnerabilities; results are under "Security" in the repository.

## 1.36.0 – 2026-11-23
- **First-time setup without a one-time code:** as long as no user exists, the first visit in the browser creates
  the admin directly (user name and password are enough). The setup code from the container log is gone.
- If you still want the code (e.g. because the container is reachable from the internet before the setup), set
  `SETUP_TOKEN=true`. The setup then works as before. The README explains the risk.
- Existing installations with users are not affected.

## 1.35.0 – 2026-11-23
- **Two-way sync creates missing folders:** if the folder of side A or side B does not exist yet on the first run,
  it is created (previously the run stopped with "directory not found", except with "Also copy the source folder
  itself"). The log lists every created folder, a dry run shows what would be created.
- Protection on later runs: if a side that existed before is missing or empty (e.g. a drive is not mounted), still
  nothing is created or distributed. The run stops and the log explains why and what to do next ("Merge again").
  "Merge again" does not create the folder in that case either.
- A dry run with a missing folder no longer requires "Merge again" afterwards.
- **Configurable update check interval:** under Settings → General → Updates enter a number and pick minutes or
  hours (5 minutes to 720 hours). The default is now 1 hour (previously a fixed 6 hours). API/MCP:
  `update_interval` (in minutes) in `PATCH /settings/update` (`update_update_settings`), `interval_minutes` in
  `GET /update`. Same permission as before ("general settings"), changes are recorded in the audit log.
- New log hints in all 5 languages.

## 1.34.0 – 2026-11-23
- **New version notice:** every 6 hours MirrorSync asks GitHub whether a newer version exists. If so, the bottom left
  shows "⬆ vX.Y.Z available" below the version number, linking to the release. Can be turned off under
  Settings → General → Updates, which also offers "Save and check now" and shows the last check. Only the installed
  version number is sent. Changing the setting is recorded in the audit log. API/MCP: `GET /update` (`get_update`),
  `POST /update/check` (`check_update`, permission "general settings"), `PATCH /settings/update` with `update_check`
  (`update_update_settings`), plus `update` in `/status` and `get_settings`. Use another repository via the
  environment variable `UPDATE_REPO`. All texts in 5 languages.
- Fixed: some texts still appeared in German in other languages: "aktiv", "immer", "aus" and "manuell" on the
  Schedules page, "sonst"/"immer" in the bandwidth preview, and the storage type names "S3 and S3-compatible" and
  "Encryption (crypt)" in the type selection when creating a storage location.

## 1.33.2 – 2026-11-23
- **GitHub repository in English:** README, CHANGELOG, compose file and workflow comments are now in English.
  The German README is still available as [README.de.md](README.de.md).
- New screenshots with the English interface.
- No changes to the app itself.

## 1.33.1 – 2026-11-23
- **Ready-made image on GitHub:** `ghcr.io/dermilderjoghurt/mirrorsync` (amd64 and arm64) with the tags `latest`,
  `1.33.1` and `1.33`, built automatically by a GitHub Action on every push to `main`.
- **Automatic releases:** when `app/VERSION` contains a new version, the Action creates the tag `vX.Y.Z` and a
  GitHub release with the matching CHANGELOG text and the ZIP.
- `docker-compose.yml` now uses the ready-made image and a normal Docker network with port 8080 instead of macvlan.
  Building it yourself still works with `build: .`.
- README: quick start with `docker run`, installation via Compose/Portainer without building, update via
  `docker compose pull`, screenshots of the interface.
- No changes to the app itself.

## 1.33.0 – 2026-11-23
- **Next run in the jobs overview:** below the status, every job shows when it starts next ("today, 14:30",
  "tomorrow, 03:00" or a date), also on phones. Live jobs show the next round, follow-up jobs an estimate based on
  the predecessor ("approx. …", or "when "…" has finished" while it runs), otherwise "manual only", "paused" or
  "none scheduled". API/MCP: `next_start` (ISO time) and `next_start_kind` in `list_jobs` and `get_job`.
- **Two-way sync with folder selection and "Copy the source folder itself":** works as with mirroring, also via
  checkboxes in the browse panel. The selection applies to both sides, everything else stays untouched on both
  sides. With the checkbox, `<side B>/<folder name>` is created and synced on the first run. The form shows the
  result. Changing it triggers a merge on the next run (without deleting).
- **Collapsible sidebar:** the arrow next to "MirrorSync" collapses it to icons only (names on hover), the content
  uses the freed width. Stored per user in the account, so it applies on all devices. No new permission needed.
  API/MCP: field `sidebar` (`full`/`mini`) on `get_user`, `list_users` and `update_user` (permission "Manage users"),
  changes are recorded in the audit log.
- All new texts in 5 languages.

## 1.32.0 – 2026-11-23
- **Audit log with details:** clicking an entry opens a window with all information: origin (web GUI with browser,
  REST API or MCP, request), full old and new values, "+ added / − removed" for lists, the whole content on delete.
  File manager: path, size, files in deleted folders, changed lines when editing (secrets masked), from/to for copy
  and move. Starts with source, destination and run.
- **Host names (FQDN) in allow and block lists**, e.g. `office.example.com` or `facebook.com`. Resolved via DNS on
  each request (5 minute cache), the page shows the current addresses.
- **Country database on a schedule:** either by interval as before or at a time on selected weekdays.
  API: `geoip_mode`, `geoip_time`, `geoip_dow`.
- The "Access blocked" page no longer mentions the emergency switch `IPGUARD_RESET` (only in the README).
- API/MCP, audit labels and all 5 languages updated.

## 1.31.0 – 2026-11-23
- **Two-way sync** (rclone bisync): in the job you first choose the type ("Mirror (one-way)" or "Two-way sync"),
  then side A and side B. Changes and deletions on both sides are transferred. The first run merges both sides
  without deleting. Conflict rule (newer wins, keep both, A or B wins; the loser is kept as `.konflikt1`),
  deletion protection in percent, "Re-merge" after an abort. Also works live. Overview, schedules and log show ⇄.
- New permission **"Set up two-way sync"** (Operator has it, Admin anyway).
- The **Tasks window** now also shows currently running jobs with percentage, bar, log link and stop; they count
  towards the number on the button and disappear when finished. The button also appears with permission "View jobs".
- API/MCP: fields `direction`, `bisync_conflict`, `bisync_max_delete`, endpoints `POST /jobs/{id}/resync` and
  `GET /jobs/running` (tools `resync_job`, `list_running_jobs`). Audit log with "Type", "Conflict rule",
  "Deletion protection (%)" and "re-merged". Everything in 5 languages.
- Live log: notice lines are now shown in the selected language.

## 1.30.0 – 2026-11-23
- **Live like mirroring:** every live round now syncs like a normal mirror run by default (`rclone sync`), so
  deletions and renames in the source reach the destination right away. "Max. deletions", versioning and excludes
  apply in every round. Rounds without changes stay silent. Existing live jobs use this mode from now on.
- Alternatively **"Fast"**: as before, only copy new and changed files (`--max-age`), delete nothing, for very
  large sources.
- Full sync in "Fast" mode now also **by interval** (every X minutes or hours), besides time of day and cron.
  Also configurable on the Schedules page.
- API/MCP: field `live_mode` (mirror|fast), `live_full` accepts `@every 6h` / `@every 90m`, `set_job_trigger`
  has `mode`. Audit log shows "Live mode". Everything in 5 languages.

## 1.29.0 – 2026-11-23
- File manager: **right-click context menu** with all actions (open, edit, download, properties, calculate size,
  rename, copy/move to …, to the other side, delete), also for several marked entries. On empty space: new folder,
  new file, upload, reload, folder sizes, select all.
- **Tasks button at the top right** on all pages (with permission "View files"). The number shows how many tasks are
  running. Clicking opens a floating window with all tasks, where they can be cancelled and removed. The box above
  the lists is gone.

## 1.28.0 – 2026-11-23
- File manager: **drag & drop**. Dragging files and whole folders from the computer uploads them. Dragging rows to
  the other side copies them (with Shift: moves), dropping on a folder puts them inside. You are asked first, on
  conflicts once "overwrite all / skip".
- File manager: the layout adapts. One storage location takes the full width, two take half each. The lists reach
  to the bottom and scroll on their own.
- File manager: "calculate" and "Folder sizes" now also show the number of subfolders and files (API `file_size`:
  `dirs`, `files`).
- File manager: tasks show status and percentage, the bar is colored (blue running, green done, red error).
  Finished tasks can be removed individually or all at once, also via API/MCP (`delete_file_task`,
  `clear_file_tasks`, permission "Edit files").
- File manager: missing modification time or permissions (e.g. on SMB) appear as "–" instead of an empty box.

## 1.27.0 – 2026-11-23
- New: **file manager** (sidebar "Files"). Pick a storage location, with "Two storage locations side by side" also
  two. Browse, see folder sizes and permissions (rwx, owner), edit text files, upload and download, create, rename
  and delete folders and files, copy and move within or between both sides. Copy and move run in the background
  with progress and can be cancelled. Deleting and overwriting ask for confirmation.
- New permissions "File manager: view / edit / delete files" (admins have them, other roles not automatically).
  The role's restrictions and "Visible to" apply. Audit log category "Files".
- API/MCP: 15 new endpoints/tools (`list_files`, `read_file`, `write_file`, `upload_file`, `download_file`,
  `copy_files`, `move_files`, `delete_files` …).
- Changed: with a selection ("Only these files and folders"), "Copy the source folder itself" is automatically off,
  greyed out in the form and ignored for existing jobs too. The selected folders then go directly into the
  destination (before e.g. `dest/share/10-Temp` instead of `dest/10-Temp`).

## 1.26.0 – 2026-11-23
- New: when creating a storage location, the **default port** of the type is prefilled (SMB 445, SFTP 22, FTP 21)
  and changes with the type. For FTP with "tls" = yes it switches to 990 and back, as long as you have not entered
  your own port. Via API/MCP without `port` the rclone default still applies.

## 1.25.0 – 2026-11-23
- New: **language of API responses per key** (Settings → API, when creating and editing). Default "Same as user":
  messages, Swagger descriptions and MCP tool texts come in the language of the user who created the key. Without
  a known user and before authentication (e.g. "API key missing") English instead of the system language.
  `?lang=` and `Accept-Language` still override. API/MCP: field `lang` on `create_api_key`/`update_api_key`,
  `effective_lang` in the key view; audit log.
- Fixed: some API error messages (key invalid, disabled, wrong IP, too many requests) and the MCP greeting were not
  translated.

## 1.24.0 – 2026-11-23
- New: **show an API key again later** (Settings → API → "Show") after confirming with password (+ 2FA code, if set
  up) or passkey. Web GUI only, not via API/MCP. Audit log "API key shown" or "… rejected", failed attempts count
  like wrong passwords. New keys are stored encrypted for this. **Keys from before 1.24.0 cannot be shown** (only
  the hash exists).
- New: **edit API keys**: name, role/permissions, expiry, IPs, groups, **disable/enable**, **pause from–to** and
  **weekly time windows**. Status in the list. API `PATCH /api-keys/{id}`, MCP `update_api_key`, audit with
  before/after.
- New: versioning with **"Keep versions"** (count) and **"at most days"**; older version folders are removed after
  each successful run (noted in the run log). Also via API/MCP (`versions_keep`, `versions_days`).
- Changed: delete buttons are called "Remove" everywhere (API keys, users, roles, groups, backups).
- Changed: Swagger documentation and openapi.json open in a new tab.
- Changed: more space between language selection and "Your last sign-ins" (My account).

## 1.23.0 – 2026-11-23
- New: **delete API keys** (Settings → API, "Delete" button with confirmation): removes the key completely, also from
  groups. Audit log entry "API key deleted"; earlier entries of the key remain. The key currently in use cannot be
  deleted. API `DELETE /api-keys/{id}`, MCP `delete_api_key`.
- **Changed (REST):** revoking is now `POST /api-keys/{id}/revoke` (before `DELETE /api-keys/{id}`, which now
  deletes permanently). The MCP tool `revoke_api_key` keeps its name and still revokes.
- Changed: in the jobs overview and on the job page the button is called "Remove" (DE Entfernen, ES Quitar,
  IT Rimuovi, FR Retirer).

## 1.22.0 – 2026-11-23
- New: **groups** (Settings → Groups, new permission "Manage groups"): users and API keys as members, optionally
  additional permissions (role + permissions of all groups; only permissions you have yourself). Membership can also
  be set on the user, groups are visible in the user list.
- New: **"Visible to"** on every job and storage location: everyone with permission (default) or only selected users
  and groups. Applies everywhere (overview, schedules, chains, source/destination, API, MCP). Admins and the creator
  of a job always see it; hiding something from yourself is not possible.
- API/MCP: `list_groups`, `get_group`, `create_group`, `update_group`, `delete_group`; `visible_to` on jobs and
  storage locations, `groups` on users and API keys. Same checks and audit as in the GUI.
- Audit log: groups, members and "Visible to" with before/after. Backup/export contains both.
- Changed: in the overview the button is now called "Delete" instead of ✕.
- Fixed: storage locations of type local/alias could not be edited ("Unknown type").

## 1.21.0 – 2026-11-22
- New: **everything in the GUI also via REST API and MCP** (view, edit, delete): schedules and chains, storage
  locations (incl. wizard questions, test, re-authorize), notifications and templates, general settings, access by
  IP/country, users, sign-in history, roles, API keys, backup/export/import/restore, templates and notifications per
  job. Every action runs through the same function as in the GUI: same checks, permissions, safeguards and audit
  entries (`API:<name>`). Secrets are write-only. Backup/import/restore only for admin roles. Swagger and MCP tools
  translated.
- New: refresh the **country database** daily, weekly, every 2 weeks, monthly (default), every 2 or 3 months
  (Settings → General, API `geoip_days`).
- New: **bandwidth in MB/s or Mbit/s** (Settings → General → Bandwidth). Applies to all displays and inputs, values
  are converted when switching, storage stays in MB/s. API: `unit` and `input_unit`.
- New: **delete jobs directly in the overview** (✕, with confirmation; only with permission "Jobs: delete").
- Improved: the pause menu in overview and schedules closes when clicking outside or with Esc.
- Fixed: the bandwidth description was partly German in other languages.

## 1.20.0 – 2026-11-22
- New: **automatic backup** (Settings → Backup) on a cron schedule. A new file only when the state changed since the
  last backup (checksum; history, sign-ins and counters do not count). Own destination folder, retention by count
  and days, optionally encrypted, optionally with run logs, "Back up now" (also forced), list of all backups with
  download, restore and delete.
- New: notification for the backup (never / on failure / always, optionally also "nothing changed") with selectable
  channels and three new template events.
- New: **multilingual**: English (default), German, Spanish, Italian, French. Language selectable during setup and on
  the login page, system language under Settings → General, own language per user under My account. Translated are
  GUI, messages, default templates, Swagger/OpenAPI and MCP tool descriptions (API: `?lang=` or `Accept-Language`).
  More languages via a JSON file in `app/i18n/`.
- Existing installations keep German as system language.

## 1.19.1 – 2026-11-22
- Fixed: the build aborted on a slow or briefly interrupted connection to PyPI ("Read timed out", then "No matching
  distribution found"). `pip` now waits 60 s instead of 15 s, retries 10 times, and the whole step is retried up to
  3 times, with a clear message if PyPI cannot be reached at all.
- waitress 3.0.0 → 3.0.2 (security fixes).

## 1.19.0 – 2026-11-22
- New: **API keys** (Settings → API, new permission `system.api`): name, role (permissions and restrictions as for
  users), optional expiry date and allowed IPs. Key shown only once, stored as SHA-256 hash, "last used" with IP,
  revoke, audit log as `API:<name>`.
- New: **REST API** under `/api/v1` (create/change/delete/start/stop/pause jobs, history, logs, storage locations
  without secrets, browse, schedules, audit log, users). Same permissions, IP blocks and failed attempt throttling as
  in the GUI, 300 requests per minute and key. OpenAPI under `/api/v1/openapi.json`, **Swagger UI** under `/api/docs`
  (included in the image, new dependency `swagger-ui-bundle`).
- New: **MCP server** under `/mcp` (Streamable HTTP, JSON-RPC) with 17 tools, visible only with matching permission.
- Job validation moved from the form into a shared function (GUI and API validate the same way).
- Export/import includes the API keys.

## 1.18.0 – 2026-11-22
- Changed: the data store is now **SQLite** (`config/mirrorsync.db`) instead of separate JSON files: jobs with
  history, settings and templates, users with 2FA and passkeys, roles, IP rules, sign-in history, audit log. All
  changes run in transactions. `rclone.conf` stays a separate file.
- **Automatic migration** on the first start: all JSON files in one transaction (all or nothing, idempotent),
  afterwards kept as backup in `config/json-backup/`. Broken file → the container does not start and names it,
  instead of starting empty.
- New: Settings → **Backup** (admins only): **export** the whole state as ZIP (database content, rclone.conf, SSH
  keys, optionally run logs), optionally encrypted with a password (AES-256-GCM/scrypt), clear warning about the
  included secrets. **Import** with checks (version, compatibility, content comparison), replacing only after
  confirmation, automatic backup in `config/backups/` before. Export, import and downloads in the audit log.

## 1.17.0 – 2026-11-22
- Changed: user and password are no longer in the compose file. On the first start a **setup wizard** in the browser
  creates the first admin. Protected by a **setup code** in the container log (`docker logs mirrorsync`, also in
  `config/setup_token`), failed attempts throttled and logged. Step 2 (optional): set up 2FA and passkey.
- New: **passkeys** (WebAuthn) as sign-in per user, without user name and password, several per user, rename/remove
  in "My account", admins can remove them under "Edit". Requires HTTPS and a domain name; via IP or http://
  MirrorSync explains why there are no passkeys. Optional setting "Public address" (or `PUBLIC_URL`). New dependency
  `webauthn==3.0.1`.
- Existing installations keep running unchanged. `WEB_USER`/`WEB_PASS` remain optional (backwards compatible), in the
  compose example only commented out for the `ADMIN_RESET` emergency.

## 1.16.0 – 2026-11-22
- New: **sync only selected files and folders.** In the source browser you tick folders and files (also in
  subfolders), "Apply" puts the base folder into the source and the selection into the new field "Only these files
  and folders". Empty = the whole folder as before.
- With a selection rclone only checks, copies and deletes within the selection (filter rules, excludes still apply).
  Everything else in the destination stays untouched; "Also delete excluded files in the destination" has no effect then.
- A single file as source is automatically turned into parent folder + selection when saving.
- Live sync, dry run, versioning and "Copy the source folder itself" work with the selection. A changed selection
  triggers a full sync again for live jobs. Overview shows "☑ only N entries", audit log "Selection".

## 1.15.0 – 2026-11-22
- Changed: the file browser now lives in the **job form**. "Browse" next to source and destination opens a panel on
  the right: pick a storage location, folders with size/date, path bar, sorting, search, "Apply".
- Excludes are picked in the same browser, now also single files (⛔ to toggle).
- Storage page is a slim list again without a browser.
- All pages use the full window width.
- New endpoint `/browse/list` (replaces `/remotes/<name>/files`).

## 1.14.0 – 2026-11-22
- New: **file browser** on the Storage page (on the right, below on phones): folders and files with size and date,
  path bar, sorting, search, SFTP/FTP from `/`, "Use as source/destination for a new job", "Copy path". Read-only,
  permission `remotes.browse` and per-storage restrictions apply.
- New: **pause** jobs (indefinitely, 1 h, 24 h, 1 week or until a date) directly in the overview or in the job; no
  starts by schedule, live or chain, automatic end of the pause, manual start still possible. Behavior in chains
  selectable: skip (follow-up jobs keep running) or stop the chain. Marked in overview and schedules, entries in the
  audit log.
- `/job/new?source=…&dest=…` prefills source and destination.

## 1.13.0 – 2026-11-22
- New: **custom notification texts** (templates) for subject and body per event (run succeeded, run failed/stopped,
  failed sign-ins, account locked, IP blocked, test), for all channels. Clickable variables, live preview with sample
  data, "Reset to default"; without changes the built-in text still applies.
- New: custom texts per job for successful and failed runs.
- New: webhook JSON body as a template with examples (Discord, Slack, Gotify, Home Assistant/n8n) and JSON
  validation; new webhook fields `event` and `title` in the default JSON.
- New variables incl. `{start}`, `{ende}`, `{dauer}` (readable), `{gestartet_von}`, `{art}` (live/mirror).

## 1.12.0 – 2026-11-22
- New: notification channel **Apprise**, global and per job, with test button.
  - Directly: Apprise URLs (one per line) via the Apprise library in the container (`apprise==2.3.0`).
  - Via an Apprise API server: with configuration key and optional tag (`/notify/<key>`) or stateless with the
    entered URLs (`/notify`).
  - Also used for messages about failed sign-ins and IP blocks.
  - URLs and key are shown masked and not written to the audit log.

## 1.11.0 – 2026-11-22
- New: start type **"Continuous (live)"** in the job and as a separate section on the Schedules page.
  - Every N minutes (default 1) a fast run with `rclone copy --max-age` that only copies files changed since the last
    successful run and deletes nothing.
  - Additional full mirror run at a selectable time (default daily 03:00) so that deletions arrive.
  - The first run and the run after changing source, destination or excludes is a full sync.
  - No overlap; runs without changes do not appear in the history and create no log; error series are reported and
    logged only once. Bandwidth rules apply.
  - Overview shows "Live, every N minutes", the next full sync and "last checked".
- New: **audit log** as a separate page (`config/audit.jsonl`): changes to jobs, schedules, storage locations, users,
  roles, settings and access rules with before/after, starts/stops, sign-ins and sign-outs, automatic blocks; user, IP
  and country per entry; secrets are never stored. Filter, search, CSV export, retention (default 365 days), new
  permission `system.audit`.

## 1.10.0 – 2026-11-22
- New: Settings → Access with protection by IP address and country (`config/ipguard.json`):
  - Block list for single IPs and networks (IPv4/IPv6, CIDR), permanent or temporary, with note and counter.
  - Allow list, e.g. only the local network (a button enters the private ranges).
  - Country rule "allow only these countries" or "block these countries" via the local country database; the local
    network is always exempt.
  - Automatic block after X failed attempts from the same IP within Y minutes, temporary or permanent, local network
    optionally exempt, with notification.
  - "Block IP" button in the sign-in history.
- Blocked addresses get a notice page (403); sign-in attempts from there appear in the sign-in history.
- Protection against self-lockout: rules that would match your own address are rejected; 127.0.0.1 (health check) is
  never blocked. Emergency reset via `IPGUARD_RESET=true`, disable via `IPGUARD=off`.
- Notice in the GUI when a reverse proxy is detected but "Reverse proxy" is not enabled.
- New permission "System: manage access by IP address and country" (Admin has it automatically).

## 1.9.0 – 2026-11-22
- Changed: user names are no longer case-sensitive when signing in. New names that only differ in case from an
  existing one are rejected. Existing conflicts (e.g. `Max` and `max`) are reported in the user list and the container
  log; until they are resolved the exact spelling applies to them.
- New: notification about failed sign-ins via webhook, email and Telegram: on every failed attempt (throttled, failed
  attempts are collected and sent bundled), only on lockout, or never.
- New: acknowledge and delete failed attempts in the sign-in history, individually, selected or all. Filter
  "Unacknowledged", unacknowledged entries are marked red, a red number at "Settings" and "Users" shows them.
  Entries from older versions count as acknowledged.

## 1.8.0 – 2026-11-22
- New: "Schedules" page in the sidebar with the sections "By time", "After another job" and "Manual only".
- By time: change time, weekdays and active directly in the list (cron expressions as a text field).
- After a job: chains below each other, starting with their starting job. Order via drag & drop or ↑ ↓, jobs can be
  dragged between chains and from "Manual only"; "Start a new chain with …". Condition (only on success / always)
  and active per job. Everything is saved immediately.
- Change the start type per entry (time / after job / manual): the job is updated and moves to the right section
  immediately. When inserting after a job, its previous successors keep running after it.
- The page uses the same data as the job form, changes apply in both directions.

## 1.7.0 – 2026-11-22
- New: "Start" section with three types: at a time, after another job, manual only.
- New: "After another job" with a selection list and condition (only on success / always). Chains over several jobs
  are possible, loops are detected and rejected. Nothing starts after a dry run or stop. The previous job's log notes
  which follow-up jobs were started.
- New: easy time setting (time + weekdays), cron expression still under "Advanced".
- Overview: chains are shown indented below their starting job ("after …", "then: …"), simple schedules in plain
  text (e.g. "Mon–Fri 03:00").
- When a job is deleted, its follow-up jobs are set to "Manual only".
- Existing jobs keep their schedule.
- New: last sign-in per user with time, IP address and country (with flag). Private addresses appear as "Local network".
- New: sign-in history (Settings → Users → Sign-in history) with successful and failed attempts, reason, IP, country
  and browser, filterable by result and user. "My account" shows your own last sign-ins.
- New: countries come from a local database (DB-IP Lite, CC BY 4.0) that the container downloads itself and refreshes
  monthly. No IP addresses are sent to third-party services. Your own `GeoLite2-Country.mmdb` in `config/geoip/` is
  preferred. Can be switched off, then only IP addresses are shown.
- New: setting "Reverse proxy": `X-Forwarded-For` is only evaluated when it is on. Security fix: before, the header
  was always trusted, which allowed bypassing the lockout after failed attempts.
- New: disable and re-enable accounts, plus a plannable lock period ("locked from", "active again from", both
  optional). Open sessions end immediately, afterwards the account becomes active again automatically.
- New: configurable lockout after failed attempts (count, duration in minutes or permanently until an admin unlocks),
  optionally with notification. "Unlock" button in the user list.
- Safeguards: there is always one active admin without a planned lock. The last admin is locked for at most
  15 minutes after failed attempts, never permanently. You cannot disable your own account.

## 1.6.0 – 2026-11-22
- New: bandwidth limit with schedule. Time windows with weekdays, time from–to and separate values for upload and
  download in MB/s, plus a limit for the time outside the windows. Windows across midnight are possible. Presets
  "weekdays 8–18 10 MB/s" and "daytime 5 MB/s", preview in plain text.
- Default under Settings → General, can be overridden per job (default, custom limits, always unlimited).
- Implemented as an rclone timetable (`--bwlimit`) that also switches during a running mirror. A `--bwlimit` in the
  additional options still takes precedence. Existing jobs stay unlimited as long as no default is set.

## 1.5.1 – 2026-11-22
- Changed: "Browse" starts at the root `/` for SFTP/SSH and FTP storage locations instead of the user's home folder.
  Selected paths are taken as absolute (e.g. `Server:/opt/data`). "⬆ .." goes up to `/` and from there to the storage
  location selection. To work in the home folder on purpose, enter `Name:` or `Name:folder` by hand; existing jobs
  do not change.
- New: MirrorSync logo as favicon in the browser tab (`favicon.ico`, SVG and home screen icon).

## 1.5.0 – 2026-11-22
- New: every run has its own log (`logs/<job>/<run>.log`) instead of one file that is overwritten on the next run.
- New: the history shows copied, deleted and errors per run. Every row is clickable and opens the full log.
- New: log view with filters (all, errors, copied, deleted, notices) with counts, search and download. Errors are
  red, copied green, deleted orange. Running runs update live.
- New: Settings → General with log retention (number of runs per job, maximum age in days) and the used space.
  New permission "System: change general settings" (Admin has it automatically).
- The previous log is migrated on the first start. Deleting a job also deletes its logs.

## 1.4.0 – 2026-11-22
- New: checkbox "Copy the source folder itself" in the job. Without it the contents of the source are mirrored as
  before, with it they go into a folder named like the source in the destination (`dest/OPNsense/…`). Deletions then
  only happen inside this folder, other folders in the destination stay untouched.
- The form shows while typing where the data ends up and in which folder deletions happen.
- Versioning, log, overview and notifications use the actual destination.
- Existing jobs do not change (checkbox is off).

## 1.3.1 – 2026-11-22
- Fixed: "Browse" with an empty field searched in `/data` and showed "directory not found" when no local folder was
  mounted. Now the list of storage locations appears first (and `/data`, if present).
- For SMB storage locations the top level shows the shares, below them the folders. "⬆ .." goes back to the storage
  location selection.
- Understandable error messages when browsing (folder not found, sign-in rejected, no connection, password/key
  missing, sign-in expired); the rclone message is shown small below.
- Folder selection for excludes now also works when the source is a storage location itself (e.g. `nas:`).

## 1.3.0 – 2026-11-22
- New: custom roles under Settings → Roles, made of 21 individual permissions for jobs, storage locations,
  notifications, users and roles.
- New: roles can be limited to selected jobs and selected storage locations. Jobs a user created stay visible to
  them. Source and destination must be in allowed storage locations.
- New: Admin, Operator and Read only are templates ("Use as template" copies a role). Admin is fixed.
- New: protection against privilege escalation: roles and users can only be created, changed or assigned with at
  most your own permissions.
- Permission changes on a role apply immediately to all its users.
- Update: existing users keep their role (Admin, Operator, Read only) with the same permissions as in 1.2.0.

## 1.2.0 – 2026-11-22
- New: multiple users under Settings → Users, with the roles Admin, Operator and Read only. Permissions are checked on
  every page and every action; buttons without permission are hidden.
- New: 2FA with an authenticator app (TOTP) with QR code and 10 backup codes, under Settings → My account. Admins can
  reset a user's 2FA.
- New: change your own password; other sessions are ended. Passwords are stored hashed.
- New: settings with tabs Users, Notifications, My account. User name and role at the bottom of the sidebar.
- New: the job history shows who started it (user or schedule).
- New: first-time setup in the GUI if no `WEB_PASS` is set; emergency reset via `ADMIN_RESET=true`.
- Update: existing installations take over `WEB_USER`/`WEB_PASS` automatically as the first admin.

## 1.1.1 – 2026-11-22
- Compose example uses port 80 (`PORT=80`), so the GUI is directly at `http://192.168.1.50`.
- Fixed: the container's health check always queried port 8080 and reported "unhealthy" with a changed `PORT`. It
  now uses the configured port.

## 1.1.0 – 2026-11-22
- New: own login page with "Stay signed in" and sign-out, instead of the browser's sign-in dialog. Protection
  against password guessing (5 failed attempts = 5 minute lockout).
- New: modern design with sidebar, overview cards, light and dark theme (switchable), better on phones.
- New: create and edit notifications directly in the job: use default, custom or none; own webhook URL, email
  recipients, Telegram chat ID and bot per job; test button.
- The overview shows per job when and where notifications are sent.
- Compose example with macvlan, environment variables as a list and a clear note about `build: .`.
- Jobs from 1.0.0 are migrated automatically.

## 1.0.0 – 2026-11-22
First version.
- One-way 1:1 mirroring (like FreeFileSync "Mirror") with rclone as sync engine
- Web GUI with password protection: create, start, stop jobs, dry run, live log, history
- Scheduling per job with cron and presets
- Storage locations for all rclone types (SMB, WebDAV, SFTP, FTP, S3, B2, Azure, Google Drive, OneDrive, Dropbox,
  pCloud, MEGA, crypt …) created, edited and tested in the GUI
- Browser sign-in (OAuth) via `rclone authorize` with instructions in the GUI
- Excludes (folders, files, patterns) with folder picker, optionally also deleted in the destination
- Versioning of deleted/overwritten files, deletion protection (max. deletions)
- Notifications via webhook, email (SMTP) and Telegram, global and per job
- Running as a relay between two remote servers (A → B) without local folders
