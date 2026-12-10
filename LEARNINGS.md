# Learnings

Root causes of the non-obvious problems hit while building the plugin, so they are not rediscovered.

## Signing in from the browser

- **gnome-keyring hides other apps' portal secrets.** Items stored through the xdg-desktop-portal
  Secret portal (schema `org.freedesktop.portal.Secret`) are listed to every client but raise
  `ItemNotFoundException` when read by anyone else. yt-dlp's keyring walk stopped at the first one.
  `ytm_auth.browser_keyring_view` skips them. Never delete them: they belong to sandboxed apps.
- **A browser sign-in goes stale in hours.** Google rotates a session's short-lived cookies
  (`__Secure-1PSIDTS`, `__Secure-3PSIDTS`, the `*SIDCC` ones) and soon refuses the old values,
  while SID and SAPISID stay. The browser keeps up as it browses; the copy saved at sign-in
  doesn't, so the account lookup got a signed-out menu and the panel said the sign-in expired.
  The worker now copies the browser's current cookies once before marking the session expired
  (`ytm_auth.renew_from_browser`), only for the same sign-in.
- **VS Code (Electron) stores its own "Chromium Safe Storage" key.** yt-dlp picks the key by label
  only, so it could take VS Code's key and fail to decrypt Chromium's cookies. The view keeps the
  item whose `application` attribute matches the browser.
- **cookies.txt kept the whole Google account.** It took every `.google.com` cookie from the
  profile; yt-dlp's YouTube sign-in needs only YouTube's. It now keeps `youtube.com` cookies
  only, and the worker prunes an older file on load.
- **A login index is not an account.** Identity keys were `authUser:brandHash`, so an upload
  queued as login 0 of one browser profile still matched after a sign-in from another profile
  (login 0 again) and would have gone to that account. The key now ends in a hash of the
  session's SAPISID cookie (`ytm_account.session_tag`); a cookie that rotates (`*PSIDTS`) must
  not be the one hashed, or every refresh looks like an account change. A key is only as good as
  its presence: the shell stamped uploads only once the worker had reported an identity, so
  one asked during a cold start went unchecked. The shell now asks for no upload until the key
  is known, and the worker refuses an unkeyed `uploadSong` under `serve`.
- **Check the file you send, and send the file you checked.** `uploadSong` checked the path, then
  ytmusicapi looked the name up again after a network round trip and opened whatever it named by
  then: in a folder another account can write to, a symlink to one of your private files. The
  worker now opens the file once (O_PATH, then a reopen through `/proc/self/fd`), checks that
  open file, and hands ytmusicapi a symlink to the descriptor. Any library call that takes a
  path and reopens it needs the same treatment.
- **A format change needs every validator found.** The identity key went from `login:brand` to
  `login:brand:session`, and the shell's `_IDENTITY_KEY` regex still allowed one colon, so every
  pending play silently lost its key and went to the worker unchecked. The JS tests used
  hand-written keys of the old form, so they passed. Tests now use the worker's real format, and
  a play without a valid key is dropped rather than sent.
- **Check and use the same client.** A lane checked the identity against `worker.yt`, then sent
  through `worker.yt` again after a network round trip, while `load()` on the main thread could
  swap it in between. `ytm_account.Bound` takes the client, identity and generation together
  under `Worker.swap_lock`, the lane sends through that client, and refuses if the generation
  moved first.
- **yt-dlp reads its cookie file late.** Given `cookiefile`, it reads the file the first time a
  lookup needs cookies, not when the instance is built, and writes it back on close. So a
  sign-in that replaced cookies.txt after the identity check signed the lookup in as the new
  session. The worker now reads YouTube's cookies with the client, under the session lock, and
  puts them in yt-dlp's jar itself (`_fill_jar`); a lookup whose cookies are not the session the
  client sends as is refused.
- **A link's owner proves something only on your own disk.** Following only links you own still
  trusted shares and USB disks, which may report every file as yours, and folders others can
  write to without the sticky bit, where another account can rename your link. `_link_problem`
  checks all three before `_resolve` follows a link by hand, plus the folder's owner (its owner
  can move your link in) and the link's own hard links. A file of yours gets the folder check too.
- **A read can be an edit.** Sorting a library page saves the order on the account, so an
  ordered read is bound like an edit (`ytm_pages.sort_client`), and so is `switchAccount`, whose
  login index only means something within the session it was read from. When a new class of
  check lands, list every request that changes the account, not only the ones in `MUTATES`.
  Stamp the key when the user acts, not when the request is sent: a view that replays its
  state (a sort kept for Back or a refresh, an account list left open) would otherwise send an
  old choice under the new identity's key. `CollectionView.orderKey` and the account rows'
  `listKey` carry the key from the press.
- **Notification servers link bare URLs.** Escaping `<` and entities is not enough: Omarchy's
  server makes any `https?://` in the text a link and opens it when a replayed card is clicked.
  `inert()` puts a word joiner after a scheme's colon.
- **mpv's ytdl hook is a command line.** It runs `yt-dlp ... -- <watch URL>` for every track
  without a stream, so other local accounts could read each video id from /proc, and it needed
  the session's cookies (which yt-dlp wrote back on exit). mpv now runs `--ytdl=no` and asks the
  shell for a stream through `user-data/ytm/want` from a deferred `on_load` hook. A deferred hook
  must also end on `playback-abort`, or a skip waits for it.
- **Notification servers decode markup more than once.** Omarchy's decodes entities up to three
  times and then re-allows `<a href>`, so escaping a title once is not enough: `ytm_notify.inert`
  turns `<` `>` and any `&` that starts an entity into look-alikes, and every notification has a
  default action so a click never opens a URL found in its text.

## YouTube Music behaviour

- **Signed-in lookups depend on the JS challenge.** With cookies, yt-dlp uses only web clients,
  whose formats need YouTube's n and sig challenges solved by yt-dlp-ejs; signed out it also has
  clients that need none. When a new player broke the solver (player `b485e332`, ejs 0.8.0,
  `a.addOnDisposeCallback is not a function`, yt-dlp/ejs#79), every **Play with your account**
  lookup came back "Requested format is not available" while signed-out ones played. Such a
  failure now retries signed out and skips the account for 30 minutes (`m_resolve`).
- **No automatic upgrades: the marketplace wants pinned dependencies.** The weekly yt-dlp upgrade
  (below) was rated Medium in the 2.1.0 update review: code nobody reviewed would run with the
  session at startup. Since 2.2.0 every package is pinned with hashes in `backend/ytm.py.lock` and
  bin/ytm syncs only `--locked`; a new yt-dlp needs a plugin release. `bin/ytm upgrade` stays as a
  by-hand escape hatch that says it leaves the pins.
- **A by-hand upgrade must not share the locked environment.** The 2.2.0 review rated
  `bin/ytm upgrade` Medium: it installed unpinned wheels into the environment the signed-in worker
  runs from and rewrote that environment's lock stamp, so the stamp no longer proved the
  environment matched the lock. Since 2.2.2 it builds a separate environment
  (`~/.local/share/omarchy-ytmusic/upgraded`, hash-checked lock first) that the launcher uses only
  while its own stamp matches this plugin version and lock.
- **The worker's yt-dlp never upgrades by itself.** bin/ytm syncs the uv environment only when the
  dependency block changes, so an unpinned `yt-dlp[default]` stayed at the version of the first
  sync (2026.10.26) while YouTube moved on. yt-dlp 2026.11.23 solves player `b485e332` (it fetches
  the `tv` player variant) with the same ejs 0.8.0. bin/ytm now upgrades yt-dlp and yt-dlp-ejs
  once a week before the worker loads them (bounded to 30 s; a failure retries at the next
  start); raising the `yt-dlp[default]>=` floor still rolls every install forward at once.
- **The account skip must outlast the worker.** The worker idles out after 3 minutes, shorter than
  a song, so the 30-minute skip in memory reset every track: each song tried the account (two
  failed lookups) before playing signed out, and the extra lookups ran into 429s that left songs
  unplayed. The failure is kept in `~/.cache/omarchy-ytmusic/account-streams-failed.json` with the
  session's tag; a new worker with the same session honours it.

- **Edits read back late.** After subscribe, unsubscribe or saving a playlist, a fresh read can
  show the old state for 3 to 8 seconds. The shell keeps the user's intent in memory (Store maps)
  instead of trusting an immediate re-read.
- **An ordered library read changes the account's saved sort.** Library lists with an `order`
  param change the sort the web shows too, as the web's own sort menu does. Tests and live checks
  read in the default order.
- **Send a library order only when the user picks one.** A remembered order sent on every load
  saved it on whatever account was in use (a brand account, another login) and undid a sort set
  on the web or phone. Only `O` sends `order`; every other read sends none and shows the option
  YouTube marks selected. The worker drops the list's cached copies on an ordered read, since an
  unordered copy from before would show the old sort.
- **A signed-in search joins the account's search history.** Every debounced search ran signed in,
  so half-typed words showed up in the web's and phone's history and in the panel's own past
  searches. Typed searches go through the anonymous client; Enter or a picked suggestion runs once
  with the account. Every other path to a signed-in search counts too: a scope or filter picked for
  words not yet submitted waits for Enter.
- **A signed-out list has no library or Listen again tokens.** Its songs all say `inLibrary: false`
  and their menus lack Save and Pin. A typed search list reads a song's own menu (`nowContext`)
  when `m` or `S` needs the tokens, instead of searching again with the account.
- **ytmusicapi's `set_tasteprofile` reports every suggestion as seen.** Given the whole profile it
  sends an impression for all ~900 suggested artists and selects only the chosen ones, which may
  count as "not interested" in the rest. `setTasteProfile` passes only the chosen artists.
- **Albums over 200 songs are cut on the album page.** The browse page serves at most 200 rows and
  no continuation; the rest comes from the album's audio playlist (`album_rest`).
- **Anonymous See all endpoints are bound to the visitor id** of the request that served them. One
  `bin/ytm` process per call gets an empty page; test them inside one long-lived worker, as the
  panel runs.
- **Skip duplicates answers with no entries when nothing was new.** The refusal's own Skip
  duplicates command returns an entry per song it adds, and none when every song was already there.
  A whole-playlist add with `DEDUPE_OPTION_DROP_DUPLICATE` returns no entries even when it adds.

## Playback

- **Omarchy's yt-dlp swapped deno for node.** Its 2026-11 update packaged yt-dlp with a nodejs
  dependency and `/etc/yt-dlp.conf` (`--js-runtimes node`), and removed yt-dlp-ejs and deno. The
  plugin required deno, so the banner asked for it, and the worker's embedded yt-dlp (which reads
  no system config, and enables only deno by default) lost its challenge solver. The worker now
  passes `js_runtimes` deno and node, and the tool check takes either.

- **The worker's yt-dlp needs `yt-dlp[default]`.** Plain `yt-dlp` from PyPI has no `yt-dlp-ejs`, so
  YouTube's JavaScript challenge cannot be solved even with deno installed. The failed load marks
  the solver unavailable for the life of the YoutubeDL instance, and every lookup after that falls
  back to the clients that need no JavaScript ("No supported JavaScript runtime could be found").
- **`uv python find --script` returns a stale environment.** It finds the environment by the
  script's path, so after the dependency block changes bin/ytm still ran the old one (the
  `yt-dlp[default]` change never reached an existing install). bin/ytm stamps the environment with
  a hash of the block and runs `uv sync --script` when it differs.
- **"Sign in to confirm you're not a bot" is about the connection, not yt-dlp.** After a burst of
  lookups (429 Too Many Requests) YouTube refuses signed-out stream lookups from the address for a
  while; an up-to-date yt-dlp with the solver gets the same answer. More lookups prolong it: the
  worker answers `BOT_CHECK` and the shell stops background lookups and playback until it lifts.

## The shell (QML)

- **On Wayland every scroll comes from a TouchPad device.** Qt's Wayland plugin registers only a
  touchpad `QPointingDevice` for the seat (when the compositor has pointer gestures), and
  `primaryPointingDevice()` then hands it to every wheel event, a mouse's included. A
  `WheelHandler` with `acceptedDevices: PointerDevice.Mouse` never fired in the panel, though it
  passed under qmltestrunner (whose wheel comes from a mouse). `PanelWheel` is a MouseArea over
  the view instead: a wheel's events have no scroll phase, a touchpad's have ScrollBegin/Update/End,
  and those it passes on to the Flickable with `wheel.accepted = false`.

- **A shell module's type beats a plugin component of the same name.** Omarchy 4.6 added
  `WheelScroll` (a WheelHandler with `flickable`) to `qs.Ui`. Files that `import qs.Ui` got it in
  place of `components/WheelScroll.qml`, so `view:` failed ("Cannot assign to non-existent
  property") and the Queue view, hence the panel, stopped loading. The component is now
  `PanelWheel`. Name plugin components so they can't collide with `qs.Ui`/`qs.Commons`
  (`ls /usr/share/omarchy/shell/Ui`), and check the journal after every Omarchy update.

- **Qt refuses duplicate method names in one component.** Two branches that each add
  `function openChooser()` to Panel.qml merge cleanly in git and then stop the whole panel loading
  ("Duplicate method name"). After any merge, load the panel (headless harness or qmllint
  `[duplicated-name]`), not only the tests.
- **A reply can land while its view is being destroyed.** Back, then a collection reply in the same
  turn, passed a `!root` check and called into an invalid context; the TypeError aborted the rest
  of that reply batch. CollectionView marks itself `_gone` in `Component.onDestruction` and every
  load handler checks it.
- **A binding read inside a change handler is stale when the Store answers synchronously.**
  CollectionView.open() runs from onEntryChanged, and a page the Store holds in memory is answered
  inside it; ResultList then read `listKey` while its binding on `entry` still held the page before
  (bindings re-run after the handler), and kept that key. The next rows change (Load all, Load more,
  `x`) took the page for a new list: cursor gone, back to the top. Make the binding depend on a
  property the handler sets before the synchronous call (`ref`), or pass the value explicitly.
- **A reply asked before a Store reset belongs to the identity before.** A collection, a
  stale-while-revalidate follow-up or a nowContext that answers after `Store.reset()` (a switch,
  sign-in, location) was kept as the new identity's. The Store counts resets (`resetEpoch`); a
  reply from an older epoch is answered `stale` and never kept, and the view asks again.
- **Hot reload keeps old compiled QML.** A real UI check needs `omarchy restart shell`.
- **A process's command line is public; mpv does not check certificates.** Every local account
  can read `/proc/<pid>/cmdline`, so a song or playlist name passed to
  `omarchy-notification-send` leaks; the worker sends notifications over the session bus
  (`ytm_notify`, jeepney) instead. mpv's `--tls-verify` defaults to off, and `--no-config`
  drops any user setting, so `bin/ytm-mpv` sets it. Both were raised by the marketplace's
  security review of another fork of this code. wl-copy too: its forked clipboard owner keeps
  its argv while it owns the clipboard, so a collaboration invite (a bearer link) went to it
  on the command line. `_wlCopy` writes the text to wl-copy's stdin and closes it (Quickshell
  closes stdin when `stdinEnabled` turns false), raised by this plugin's own review.
