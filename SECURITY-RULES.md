# Security rules

Rules every change to tim.ytmusic must keep. Each one is a finding the Omarchy plugin
marketplace's review has raised, or would raise; breaking one costs a review round. The
security gate's review blocks a change that breaks one, and the tests named under each rule
check it on every `scripts/test.sh`. A rule changes only with Tim's OK.

## 1. The helper runs only the package versions this plugin version was reviewed with

Why: the helper holds your YouTube session; code nobody reviewed must never start with it.
Nothing upgrades by itself. Packages are pinned with hashes in `backend/ytm.py.lock`, none
younger than a week when locked, all from PyPI; nothing is built from source, no stray uv
config steers an install, and uv never downloads a Python. Only `bin/ytm upgrade`, typed by
the user, leaves the lock, and says so. It never changes the locked environment or its stamp:
it builds a separate one (the lock's versions, checked against its hashes, plus the newest
yt-dlp), which the helper runs only for the plugin version and lock it was built for, until
`--undo` or the next plugin version deletes it.
Enforced by: `tests/backend/test_dependencies.py`

## 2. No private text on a command line

Why: every account on the computer can read every process's command line.
Song titles, video ids, invite links, notification text and clipboard text go over stdin or
the session bus, never as arguments; mpv never runs yt-dlp.
Enforced by: `tests/backend/test_streams.py`, "test_mpv_runs_no_ytdlp_and_gets_no_cookies";
otherwise review only

## 3. Everything is sent as the account it was asked under

Why: an edit, upload or play under the wrong brand account or login is someone else's data.
The worker checks the identity at send time, through the same client and cookies it sends
with, and sends nothing when they differ or are unknown. Keys name the sign-in session, not
only a login index.
Enforced by: `tests/backend/test_account_privacy.py`

## 4. Connections check certificates and go only where expected

Why: a forged server would see the session or feed the player.
mpv checks TLS (`--tls-verify=yes`), stream URLs must be YouTube's, covers come only from
YouTube and Google image hosts over HTTPS, and cookies go to YouTube only.
Enforced by: `tests/backend/test_streams.py`, "test_mpv_checks_tls_certificates";
`tests/backend/test_account_privacy.py`, "test_only_youtube_stream_urls_reach_mpv" and
"test_a_tracking_url_off_youtube_gets_no_cookies"; `tests/backend/test_cache.py`,
"test_thumb_hosts_are_restricted"

## 5. Your files stay private to you

Why: the session and cache hold your cookies and listening history.
Session and cache folders are 0700 and their files 0600, under your home and runtime
folders, never in `/tmp` or another shared place.
Enforced by: `tests/backend/test_auth.py`, "test_paste_sign_in_writes_private_files";
`tests/backend/test_cache.py`, "test_put_get_age_and_private_files"

## 6. Another account cannot change what gets uploaded

Why: a file swapped or linked by someone else would be uploaded to your account.
An upload opens the file once and sends that open file; links are followed only when yours,
on your own disk, in a folder only you can change; files in folders others can change, and
hard-linked files without the kernel's protection, are refused.
Enforced by: `tests/backend/test_uploads.py`, the "name swapped", "link" and "folder others
can change" tests

## 7. Text from YouTube never becomes markup, a link or a command

Why: a crafted title would otherwise run something or open a page from a notification.
Notification text is escaped and every notification has a default action; external text
reaches processes only as argument-array items or positional parameters, never a shell
string.
Enforced by: `tests/backend/test_notify.py`, "test_remote_text_never_becomes_markup";
otherwise review only
