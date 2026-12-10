```text
                 ▄▄▄
 ▄█████▄    ▄███████████▄    ▄███████   ▄███████   ▄███████   ▄█   █▄    ▄█   █▄
███   ███  ███   ███   ███  ███   ███  ███   ███  ███   ███  ███   ███  ███   ███
███   ███  ███   ███   ███  ███   ███  ███   ███  ███   █▀   ███   ███  ███   ███
███   ███  ███   ███   ███ ▄███▄▄▄███ ▄███▄▄▄██▀  ███       ▄███▄▄▄███▄ ███▄▄▄███
███   ███  ███   ███   ███ ▀███▀▀▀███ ▀███▀▀▀▀    ███      ▀▀███▀▀▀███  ▀▀▀▀▀▀███
███   ███  ███   ███   ███  ███   ███ ██████████  ███   █▄   ███   ███  ▄██   ███
███   ███  ███   ███   ███  ███   ███  ███   ███  ███   ███  ███   ███  ███   ███
 ▀█████▀    ▀█   ███   █▀   ███   █▀   ███   ███  ███████▀   ███   █▀    ▀█████▀
                                       ███   █▀

           ━━━━━━━━  YouTube Music · a native Omarchy plugin  ━━━━━━━━
```

<div align="center">

# YouTube Music for Omarchy

[![Release](https://img.shields.io/github/v/release/InsightfulAnalytics/omarchy_ytmusic?label=release)](https://github.com/InsightfulAnalytics/omarchy_ytmusic/releases)
[![License: MIT](https://img.shields.io/github/license/InsightfulAnalytics/omarchy_ytmusic)](LICENSE)
[![Omarchy shell plugin](https://img.shields.io/badge/Omarchy-shell%20plugin-1f2335)](https://github.com/basecamp/omarchy)
![Memory](https://img.shields.io/badge/memory-~75%20MiB%20playing%20%C2%B7%200%20idle-2ea44f)

Plugin id `tim.ytmusic` · the Omarchy logo is from [basecamp/omarchy](https://github.com/basecamp/omarchy) (MIT)

</div>

YouTube Music in the Omarchy bar, without a browser: a native panel inside
`omarchy-shell`, [ytmusicapi](https://github.com/sigma67/ytmusicapi) for
search and your library, yt-dlp (inside the worker) for the audio streams, and mpv to play them.
Nothing is downloaded to disk.

Version 2.2.2. Not affiliated with YouTube or Google: it uses the unofficial
ytmusicapi and yt-dlp, which can break when YouTube changes something. The
helper's Python packages, yt-dlp included, are pinned with hashes in
`backend/ytm.py.lock`: a new yt-dlp arrives with a plugin update
(`omarchy plugin update`), or sooner by hand with `bin/ytm upgrade`.

## Everything the web app does

The panel matches [music.youtube.com](https://music.youtube.com) feature for
feature: every tab (Home, Explore, Library), every page (albums, playlists,
artists, mixes, podcasts, episodes, profiles, charts, moods and genres), every
shelf with its See all and Play all, every three-dot menu entry, and the
account settings (brand accounts, audio quality, content location, history).
Your playlists are fully editable, collaborators, voting and suggestions
included, and uploads, Listen again pins, the taste profile and Home's
feedback all work as they do on the web.

Three things stay on the web, by design:

- **Video**: music videos play as audio only.
- **Reporting a song**: YouTube's moderation form needs a browser. Copy link
  gives you the URL to report it from.
- **Setting a custom playlist image**: it needs YouTube's file uploader.
  Removing one is in the playlist editor.

## And more than the web app

- **No browser, almost no memory**: about 75 MiB while playing and nothing
  when idle, against ~700 MiB for a browser-based player.
- **Keyboard first**: every action has a key (`j` / `k` to move, `n` play
  next, `p` add to playlist, `x` remove, `?` lists them all), and Back
  returns to the row you left.
- **Picks up where you stopped**: the queue, the song and its position come
  back after mpv quits, a logout or a reboot.
- **Find in any long list**: `f` filters a playlist, Liked Music, History,
  an album or a podcast's episodes by title, artist or album, ignoring case
  and accents.
- **Edit the playlist that's playing**: take a song out of your playlist
  straight from its queue row, its menu or the Now controls.
- **Playback speed for music too** (0.5x to 2x), kept apart from podcast
  episodes' speed, and a **Dynamic** loudness mode besides YouTube's own
  levelling.
- **Private typing**: results while you type are read signed out, so
  half-typed words never land in your YouTube search history. Plays reach
  your history only if you turn **Record plays** on.
- **Fast starts**: the songs you're likely to play next are looked up ahead
  (the next one starts in about half a second), and pages and covers come
  from a disk cache.
- **Scriptable**: media keys, the OSD, `omarchy-shell ytmusic play "song"`
  and the `bin/ytm` command line (search, upload, join a collaborative
  playlist).

## At a glance

- 🔎 **Search** as you type, like the web: songs, videos, albums, artists, playlists, podcasts, episodes and profiles, Show all, spelling fixes, your library and uploads, and suggestions with your past searches
- 🎶 **Queue** with shuffle, repeat and autoplay (similar songs when it runs out); while it plays one of your playlists, take a song out of that playlist from its row, its menu or Now
- 🎤 **Lyrics**, time-synced where YouTube has them, **Related** and song credits for what's playing
- 📚 **Your library**: playlists (create, add, remove, delete; edit, reorder, suggestions, collaborators and votes; save whole albums, playlists or the queue into one), songs (with Shuffle all), albums, artists, subscriptions, recent activity and the profiles you subscribe to, each in YouTube's sort orders; save albums, playlists and songs to it and subscribe to artists, channels and profiles (`S`); likes, dislikes (`D`) and Liked Music, History (remove entries; your plays go there once you turn it on), Home, Your channel
- 👤 **Artist and album pages**, one click from what's playing: every shelf of an artist's page (top songs, albums, singles, videos, live performances, playlists, related artists) with See all, Shuffle, Radio and About
- 🏠 **Home** as the web has it: every shelf (Listen again, Mixed for you, New releases, Recaps, Quick picks...) with See all and Play all, and the mood chips (Relax, Workout, Podcasts...)
- 🧭 **Explore**: new albums and singles, Top songs and Trending with their chart ranks, new music videos, Charts for Global and YouTube's 68 chart countries, and every mood and genre
- 📌 **Recommendations**: pin songs, albums, playlists and artists to Listen again, Not interested and Don't recommend artist on Home's cards, and artists you like added to your taste profile
- 🎧 **Podcasts**: shows, episodes with chapters, Episodes for Later, New episodes and channels, each episode resuming where you left it
- ⏯️ **Media keys and OSD** over MPRIS; the bar shows a music icon

## Screenshots

<table>
  <tr>
    <td align="center" width="33%"><img src="docs/screenshot-now.png" alt="Now tab: cover, seek bar, like, dislike, shuffle, transport, repeat, remove from and add to playlist, volume, and the queue playing from a playlist"><br><b>Now</b><br><sub>The song, its controls and the queue</sub></td>
    <td align="center" width="33%"><img src="docs/screenshot-lyrics.png" alt="Now tab showing the lyrics of the song that's playing"><br><b>Lyrics</b><br><sub>Time-synced where YouTube has them</sub></td>
    <td align="center" width="33%"><img src="docs/screenshot-related.png" alt="Now tab showing Related: songs you might also like"><br><b>Related</b><br><sub>More like what's playing</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshot-search.png" alt="Search tab: typing daft punk shows suggestions, the artist and songs"><br><b>Search</b><br><sub>Results as you type, read signed out</sub></td>
    <td align="center"><img src="docs/screenshot-library.png" alt="Library tab: playlists, songs, albums, artists and subscriptions"><br><b>Library</b><br><sub>Your playlists, songs, albums and artists</sub></td>
    <td align="center"><img src="docs/screenshot-home.png" alt="Home tab: mood chips and shelves such as Listen again and Quick picks"><br><b>Home</b><br><sub>Every shelf and mood chip from the web</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/screenshot-explore.png" alt="Explore tab: New releases, Charts, Moods and genres, then new albums and singles"><br><b>Explore</b><br><sub>New releases, charts, moods and genres</sub></td>
    <td align="center"><img src="docs/screenshot-artist.png" alt="Artist page: top songs, albums, singles and related artists, with Shuffle and Radio"><br><b>Artist pages</b><br><sub>Every shelf, with Shuffle and Radio</sub></td>
    <td align="center"><img src="docs/screenshot-menu.png" alt="A song's menu: play next, add to queue, start radio, add to playlist, go to artist and album, like, share"><br><b>Menus</b><br><sub>The web's three-dot menu, on every row</sub></td>
  </tr>
</table>

```text
Memory while playing (PSS, measured on a 16 GB Omarchy laptop)

Chromium-based player   ████████████████████████████████████████   ~700 MiB
this plugin, playing    ████                                        ~75 MiB
this plugin, idle                                                     0 MiB
```

## Install

```bash
omarchy-pkg-add uv mpv-mpris    # mpv, yt-dlp (with node) and wl-clipboard already come with Omarchy; it dropped mpv-mpris in 4.6
omarchy plugin add https://github.com/InsightfulAnalytics/omarchy_ytmusic.git --enable
```

`uv` runs the ytmusicapi helper (it builds its own Python environment on
first use), node (or deno, if you have it) runs yt-dlp's solver for YouTube's
JavaScript challenge and
`wl-copy` (wl-clipboard) puts Copy link on the clipboard; if one is missing,
the panel shows a banner with an **Install** button. `omarchy plugin update`
pulls new versions, including newer pinned yt-dlp.

Then:

- **Sign in** for your playlists, likes, history and Home: Library → **Sign
  in** (or `~/.config/omarchy/plugins/tim.ytmusic/bin/ytm auth`). It copies
  your YouTube session from Chromium, or from Chrome when Chromium has none,
  so be signed in to YouTube there.
  Search and playback work without it.
- **Add a shortcut** in `~/.config/hypr/bindings.lua`. This one takes over
  Omarchy's own Music key:

  ```lua
  o.rebind("SUPER + SHIFT + M", "YouTube Music", { panel = "tim.ytmusic" })
  ```

- **Check the installation**: `~/.config/omarchy/plugins/tim.ytmusic/bin/ytm selftest --online`.

Uninstall: `bin/ytm logout`, then `omarchy plugin remove tim.ytmusic` and
`rm -rf ~/.cache/omarchy-ytmusic`.

## Using it

Click the bar icon (or your shortcut) to open the panel; middle click
plays and pauses, the wheel skips. The five tabs are **Now** (the song,
the queue, lyrics and Related), **Search**, **Library**, **Home** and
**Explore**; `1` to `5` switch between them. Every row has a menu (`m`,
right-click or its ⋮ button) with the same entries as the web's three-dot
menu, and `M` opens the page's own menu (on Library, your account).

| Keys | |
|---|---|
| Move | `j` / `k` / `↑` / `↓` · `g` / `G` first and last row · `Enter` play or open · `Esc` back · `/` search · `h` / `l` the page's chips, or seek 10 s on Now |
| Play | `Space` play/pause · `n` play next · `a` add to queue · `R` start radio · `s` shuffle · `r` repeat · `[` / `]` speed |
| Song | `L` like · `D` dislike · `S` save to library or subscribe · `p` add to playlist · `A` go to artist · `o` go to album · `x` remove · `J` / `K` move a song in the queue or your playlist |
| Pages | `m` the row's menu · `M` the page's menu · `f` find in the list · `O` next sort order · `e` edit your playlist · `y` Queue, Lyrics or Related · `t` tune the queue · `?` every key |

Every feature in detail, tab by tab: [docs/FEATURES.md](docs/FEATURES.md).

### Signing in

`bin/ytm auth` (or **Sign in** in the Library tab) copies the YouTube session
from your Chromium profile (`~/.config/chromium/Default`), or from Chrome's
when Chromium has no YouTube session (another one with
`--from-browser chromium:PROFILE` or `--from-browser chrome:PROFILE`)
straight from the cookie store, never
through the clipboard (Omarchy's clipboard history is saved in plain text).
The new session is verified before it replaces the old one. If YouTube stops
accepting it you get one notification (click it to sign in again) and a
banner in the panel, while search and playback keep working.
`bin/ytm auth --paste` accepts request headers instead.

### From a script

```bash
omarchy-shell ytmusic status                    # JSON: player, worker, auth, now playing, queue
omarchy-shell ytmusic play "boards of canada"   # search songs, play the best match
omarchy-shell ytmusic queue "nils frahm says"   # search songs, add the best match
omarchy-shell ytmusic playPause|next|previous|stop|resume
omarchy-shell ytmusic seek 90
omarchy-shell ytmusic volume 60
omarchy-shell ytmusic search "query"            # open the panel on the results
omarchy-shell ytmusic like|unlike|toggleLike    # the song playing
omarchy-shell ytmusic shuffle|repeat|autoplay|recordPlays
bin/ytm upload ~/Music/song.mp3                 # a file to your uploads (- reads the path from stdin)
wl-paste | bin/ytm join -    # join a collaborative playlist from its invite link (or: bin/ytm join --clipboard)
```

Anything typed as an argument (a search, a file name) is on that command's
command line while it runs, which other accounts on this computer can read.
The panel never puts your text there; for a file name you would rather keep
off it, use the panel's upload field or `bin/ytm upload -`.

## How it works

```mermaid
flowchart LR
    subgraph shell["omarchy-shell (Quickshell)"]
        bar["Bar widget<br/>music icon"]
        panel["Panel<br/>Now · Search · Library · Home · Explore"]
        svc["Service<br/>queue · state · IPC"]
        bar --> svc
        panel --> svc
    end
    svc -- "JSON lines<br/>started on demand" --> worker["Python worker<br/>ytmusicapi · yt-dlp"]
    svc -- "JSON IPC socket" --> mpv["mpv<br/>systemd user unit, audio only"]
    worker --> yt[("YouTube Music")]
    mpv --> yt
    mpv -- "MPRIS" --> keys["Media keys · OSD"]
```

mpv runs in its own systemd user unit, so music keeps playing through shell
restarts, and quits after 5 minutes idle (30 paused). The worker starts when
the panel needs it and exits after 3 idle minutes. The panel is unloaded 45 s
after it closes.

## Privacy and security

- The session lives in `~/.config/omarchy-ytmusic/` (0700; `browser.json`,
  `cookies.txt`, `account.json` 0600). The shell reads only `account.json`
  (name, handle, photo) and `identity.json` (ids only, below), nothing
  else there; only the worker reads the session. `cookies.txt` holds
  YouTube's cookies only (no other Google cookie). mpv never gets cookies
  and never runs yt-dlp: the worker looks every stream up in-process, and
  mpv plays the URL it hands over. `identity.json`
  (0600) holds only the ids of the identity in use (a brand account's
  pageId, a login index); the names of the session's identities stay in
  the worker's replies and the shell's memory (`accounts` is not cached),
  never in a file or the log.
- No session data in the git history (scanned for cookie values and account
  e-mails), the journal, `omarchy-shell ytmusic status` or process command
  lines. Recorded fixtures are scrubbed, and `scripts/test.sh` fails on
  cookie-looking data in them.
- `~/.cache/omarchy-ytmusic/` is 0700, `data/` and `thumbs/` files 0600. The
  shell writes `session.json`, `player.json`, `searches.json`, `queue.json`,
  `positions.json` and `pending-plays.json` with the
  default umask (0644); the 0700 directory keeps them private.
- Covers are only downloaded over HTTPS from YouTube/Google image hosts.
- No song, video id, invite link or other private text on a command line,
  where every local account can read it: the worker sends notifications
  over the session bus (`backend/ytm_notify.py`), the clipboard gets text on
  wl-copy's stdin, `bin/ytm join` and the `join` IPC read the invite link
  from stdin or the clipboard, and mpv runs no yt-dlp (`--ytdl=no`).
- Notification text from YouTube cannot become markup or a link, and a
  click on one of ours never opens a URL found in its text.
- Every edit names the account it was asked under: the worker refuses one,
  sending nothing, when another identity is in use by its turn (a switch,
  a sign-in from another browser profile) or before any was known, and
  uploads and plays go through the very client that was checked.
- An upload opens the file once and sends that open file: renaming or
  swapping a file in a shared folder after it was checked changes nothing.
  A link on the path is followed only when it is yours, on your own disk,
  in a folder only you can change; anything else asks for the file itself.
  A file of yours in a folder other accounts can change is refused.
- mpv checks TLS certificates (`--tls-verify=yes`; mpv's default is off), as
  the worker's and yt-dlp's requests already do.
- External text never reaches a shell: processes get argument arrays, mpv titles use byte-length quoting, and the two `sh -c`
  calls (mkdir for the cache, the tool check) take their arguments as
  positional parameters (`$1`, `$@`: the cache path, fixed tool names).
- The `ytmusic` IPC target, like all Omarchy shell IPC, answers any process of
  your user (including `signOut`).
- The helper's Python packages are pinned with hashes
  (`backend/ytm.py.lock`, none younger than a week when locked) and
  installed only as locked (`uv sync --locked`); nothing upgrades by itself,
  nothing is built from source, no uv config from the current directory is
  read, and uv never downloads a Python. Newer
  packages come only with a new plugin version, or when you run
  `bin/ytm upgrade` yourself: it builds a separate environment in
  `~/.local/share/omarchy-ytmusic/upgraded` (the locked versions, checked
  against the lock's hashes, plus the newest yt-dlp and yt-dlp-ejs from
  PyPI) and never changes the pinned one. The helper uses it until the next
  plugin version or `bin/ytm upgrade --undo`, which delete it.

## Troubleshooting

| Symptom | What to do |
|---|---|
| "YouTube Music playback keeps failing" | yt-dlp is probably out of date for a YouTube change: first `omarchy plugin update`; if a fixed yt-dlp is out but not yet in a plugin version, `~/.config/omarchy/plugins/tim.ytmusic/bin/ytm upgrade` builds a separate environment with the newest one, which the helper uses until the next plugin update (outside the pinned, reviewed versions; the pinned environment stays as it is, and `bin/ytm upgrade --undo` goes back). Then wait for the helper to restart (3 idle minutes) or run `omarchy restart shell`, then press play (it continues from the song that failed). `mpv --no-video 'https://www.youtube.com/watch?v=…'` shows yt-dlp's own error. |
| "YouTube is refusing playback for now" | YouTube's bot check: too many requests from this connection (or a shared or VPN address). Waiting is the fix, usually minutes to an hour; for ten minutes the panel looks nothing up in the background. Then press play. Signed in, **Play with your account** (Library's `M` menu) gets past it. When its lookups fail (a YouTube player yt-dlp cannot solve yet), songs play signed out for 30 minutes on their own. |
| "Can't reach YouTube Music" | No connection. Press play once it's back; the queue is kept. |
| Sign-in expired (banner, notification) | A Chromium sign-in renews itself from Chromium while Chromium stays signed in to the same account. Otherwise make sure you're signed in to YouTube in Chromium, then **Sign in again** (or `bin/ytm auth`). `bin/ytm auth --from-browser chromium:"Profile 1"` picks another profile. |
| Library, playlist or Home looks stale | It refreshes itself right after showing the cached copy. `rm -rf ~/.cache/omarchy-ytmusic/data` is always safe. |
| No bar icon | `omarchy plugin list \| grep ytmusic`, `omarchy plugin validate ~/.config/omarchy/plugins/tim.ytmusic`. |
| Something odd | `omarchy-shell ytmusic status \| jq` (player, worker, auth, last error), `bin/ytm selftest --online`, `journalctl --user -b \| grep ytmusic`. mpv itself runs with `--no-terminal`, so it logs almost nothing. |
| Start over | `bin/ytm logout` and `rm -rf ~/.cache/omarchy-ytmusic`. |

## Credits

Built on [Damir Sagi's omarchy-ytmusic](https://github.com/Damir-VistaBlox/omarchy-ytmusic)
(MIT), extended to the whole of YouTube Music's web app.
[ytmusicapi](https://github.com/sigma67/ytmusicapi),
[yt-dlp](https://github.com/yt-dlp/yt-dlp) and [mpv](https://mpv.io) do the
heavy lifting.

## Development

How it is put together, the worker protocol and the measurements behind
the design: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Root causes of past
bugs: [LEARNINGS.md](LEARNINGS.md). Run the tests with `scripts/test.sh`.

## License

MIT: see [LICENSE](LICENSE).
