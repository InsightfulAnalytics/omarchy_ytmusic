"""Resolve playable audio stream URLs with yt-dlp inside the long-running
worker, so each track skips yt-dlp's start-up and reuses its player cache
(measured: ~1.0-1.4 s warm vs ~2 s for a fresh yt-dlp per track).

mpv plays the returned URL through mpv/ytm-streams.lua while its playlist
keeps the youtube.com URL. Stream URLs expire (YouTube puts the time in the
URL) and are tied to this network; the Lua script falls back to yt-dlp when
one fails. Like mpv, this streams without the account unless
YTM_STREAM_WITH_ACCOUNT=1 or the request asks for it (``account: true``,
e.g. for uploads); each mode has its own yt-dlp instance.

YouTube's JS challenge is solved by yt-dlp-ejs with deno or node
(JS_RUNTIMES): yt-dlp enables only deno by default, and Omarchy's yt-dlp
package replaced deno with node (its /etc/yt-dlp.conf, which the embedded
yt-dlp does not read).

Uploaded songs play only as the account, and an upload's lookup may still
fail here; the shell then lets mpv's
yt-dlp load it with the account's cookies (a per-file
``ytdl-raw-options-append``) and stops asking for uploads this session.

With the worker setting ``normalize`` at "youtube", a lookup also
answers the song's loudness (see the loudness section below). The setting
``quality`` picks the yt-dlp format (see the quality section).
"""

import re
import threading
import time
from collections import OrderedDict

import ytm_normalize as norm
from ytm_proto import WorkerError

FORMAT = "bestaudio[acodec=opus]/bestaudio/best"


def stream_url_ok(url):
    """Only an https URL on YouTube's video servers (googlevideo.com; an
    upload streams from a *.c.youtube.com host) is handed to mpv, which
    would open any protocol it is given (file://, lavfi, edl, ...)."""
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and host.endswith((".googlevideo.com", ".c.youtube.com"))
# yt-dlp's js_runtimes option: deno first, else node (whichever is on PATH).
JS_RUNTIMES = {"deno": {}, "node": {}}
WATCH_URL = "https://www.youtube.com/watch?v="
DEFAULT_LIFETIME = 5 * 3600
_EXPIRE = re.compile(r"[?&/]expire[=/](\d+)")


class StreamError(Exception):
    def __init__(self, code, message, retryable=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def parse_expiry(url, now=None):
    match = _EXPIRE.search(url or "")
    if match:
        return int(match.group(1))
    return int((now if now is not None else time.time()) + DEFAULT_LIFETIME)


class _Quiet:
    def debug(self, message, **kwargs):
        pass

    def info(self, message, **kwargs):
        pass

    def warning(self, message, **kwargs):
        norm.log(f"yt-dlp: {message}")

    def error(self, message, **kwargs):
        pass  # raised as an exception right after; reported from there


BOT_CHECK_WORDS = ("not a bot", "too many requests", "http error 429")


def _error(exc):
    message = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    message = re.sub(r"^ERROR:\s*", "", message)
    lowered = message.lower()
    # YouTube refusing this connection: its bot check, or rate limiting. Not
    # retryable, and before NETWORK: a 429 also reads "unable to download".
    if any(word in lowered for word in BOT_CHECK_WORDS):
        return StreamError("BOT_CHECK", message)
    if any(word in lowered for word in ("unavailable", "private video", "removed", "not available", "members-only")):
        return StreamError("NOT_FOUND", message)
    if any(word in lowered for word in ("unable to download", "timed out", "connection", "network", "temporary failure")):
        return StreamError("NETWORK", message, True)
    return StreamError("UPSTREAM", message)


def _fill_jar(ydl, records):
    """Put ``records`` (ytm_auth.cookie_record dicts) in yt-dlp's cookie jar."""
    from http.cookiejar import Cookie

    jar = ydl.cookiejar
    for r in records:
        domain = r["domain"]
        jar.set_cookie(Cookie(0, r["name"], r["value"], None, False, domain, True, domain.startswith("."),
                              r["path"] or "/", True, bool(r["secure"]), r["expires"] or None, not r["expires"],
                              None, None, {}))


class Resolver:
    """Two yt-dlp instances for the worker's lifetime, each imported and built
    on first use: an anonymous one and one with the account's cookies."""

    def __init__(self, factory=None):
        self._factory = factory
        self._ydl = {}
        # The warm-up thread and the worker's streams lane may both get here
        # first; lookups themselves only ever run on the lane.
        self._lock = threading.Lock()
        # The songs' loudness, for the worker's lifetime.
        self.loudness = Loudness()

    @staticmethod
    def wants_account(account=None, cookies=None):
        """Whether a lookup uses the account: asked for, with the session's cookies."""
        return bool(account) and cookies is not None and bool(cookies.records)

    def options(self, fmt=FORMAT):
        """yt-dlp's options; never a cookie file (it would read it whenever it
        first needs it, and write it back when it closes): an account
        instance gets its cookies in memory (_fill_jar)."""
        opts = {
            "format": fmt,
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "logger": _Quiet(),
            "js_runtimes": {name: dict(conf) for name, conf in JS_RUNTIMES.items()},
        }
        return opts

    def _client(self, cookies=None, fmt=FORMAT):
        # One instance per format (the audio quality) and session (the
        # cookies' tag; "" signed out), each built on first use.
        key = (cookies.tag if cookies is not None else "", fmt, cookies is not None)
        with self._lock:
            if key not in self._ydl:
                opts = self.options(fmt)
                if self._factory is None:
                    import yt_dlp

                    ydl = yt_dlp.YoutubeDL(opts)
                else:
                    ydl = self._factory(opts)
                if cookies is not None:
                    _fill_jar(ydl, cookies.records)
                self._ydl[key] = ydl
            return self._ydl[key]

    def forget_account(self):
        """Drop the instances built with the account's cookies: yt-dlp reads
        the cookie file once, so after a sign-in or an identity change the
        next account lookup builds one with the new file."""
        with self._lock:
            for key in [key for key in self._ydl if key[2]]:
                del self._ydl[key]

    def warm(self, quality=None, cookies=None):
        try:
            self._client(cookies if self.wants_account(True, cookies) else None, format_for(quality))
        except Exception as exc:  # noqa: BLE001 - resolve() reports it properly later
            norm.log(f"could not load yt-dlp: {type(exc).__name__}: {exc}")

    def resolve(self, video_id, account=None, loudness_from=None, quality=None, cookies=None):
        """The stream URL and when it opens (``availableAt``, Unix seconds or
        None); with ``account`` and ``cookies`` (a CookieSet) the lookup
        signs in with those cookies, else it is anonymous.

        With ``loudness_from`` (a ytmusicapi client) the reply also
        carries ``loudnessDb``: a number, or None when YouTube gave none or
        the lookup failed (it never fails the lookup itself). ``quality``
        (low, normal, high; None is high) picks the format.
        """
        use_account = self.wants_account(account, cookies)
        try:
            ydl = self._client(cookies if use_account else None, format_for(quality))
            info = ydl.extract_info(WATCH_URL + video_id, download=False)
        except Exception as exc:  # noqa: BLE001 - yt-dlp raises DownloadError and friends
            raise _error(exc) from exc
        requested = info.get("requested_formats") or []
        url = info.get("url")
        if not url and requested:
            url = requested[0].get("url")
        if not url:
            raise StreamError("UPSTREAM", "YouTube returned no playable audio stream")
        if not stream_url_ok(url):
            raise StreamError("UPSTREAM", "YouTube returned a stream from an unexpected place")
        available_at = info.get("available_at")
        if available_at is None:
            available_at = max((f["available_at"] for f in requested if f.get("available_at") is not None), default=None)
        result = {
            "videoId": video_id,
            "url": url,
            "expires": parse_expiry(url),
            "availableAt": available_at,
            "format": info.get("format_id"),
            "codec": info.get("acodec"),
            "abr": info.get("abr"),
            "account": use_account,
        }
        if loudness_from is not None:
            result["loudnessDb"] = self.loudness.get(loudness_from, video_id)
        return result


# ---- loudness ------------------------------------------------------------
# The shell's loudness levelling (prefs.normalize, sent as the worker setting
# `normalize`): with "youtube", resolve also answers YouTube's loudness for
# the song, playerConfig.audioConfig.loudnessDb of its player response (dB
# above YouTube Music's loudness target; the shell turns a song down by that
# much when it is positive, as the web player does). ytmusicapi's get_song()
# sends that request but drops playerConfig from its reply, so the worker
# sends the same `player` request itself, through the account client (one
# HTTP request, counted in the reply). Values are kept per video in an LRU of
# LOUDNESS_MEMO; a failed request answers None and is not kept.

NORMALIZE_MODES = ("off", "youtube", "dynamic")
LOUDNESS_MEMO = 500


def validate_normalize(value):
    if value not in NORMALIZE_MODES:
        raise WorkerError("BAD_REQUEST", f"'normalize' must be one of {', '.join(NORMALIZE_MODES)}")
    return value


# configure() keys this module owns (ytm.py's core lists them).
SETTINGS = {"normalize": validate_normalize}


def player_body(video_id):
    """get_song()'s request body (ytmusicapi 1.12.2 mixins/browsing.py)."""
    from ytmusicapi.mixins._utils import get_datestamp

    return {
        "playbackContext": {"contentPlaybackContext": {"signatureTimestamp": get_datestamp() - 1}},
        "video_id": video_id,
    }


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def loudness_db(response):
    """The song's loudnessDb in a player response: playerConfig.audioConfig's,
    else its first audio format's; None when there is neither."""
    if not isinstance(response, dict):
        return None
    audio = ((response.get("playerConfig") or {}).get("audioConfig") or {})
    value = _number(audio.get("loudnessDb"))
    if value is not None:
        return value
    formats = (response.get("streamingData") or {}).get("adaptiveFormats") or []
    for fmt in formats:
        if isinstance(fmt, dict) and str(fmt.get("mimeType") or "").startswith("audio/"):
            value = _number(fmt.get("loudnessDb"))
            if value is not None:
                return value
    return None


class Loudness:
    """loudnessDb per video, least recently used out first past ``size``."""

    def __init__(self, size=LOUDNESS_MEMO):
        self.size = size
        self._memo = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self):
        return len(self._memo)

    def get(self, client, video_id):
        with self._lock:
            if video_id in self._memo:
                self._memo.move_to_end(video_id)
                return self._memo[video_id]
        try:
            value = loudness_db(client._send_request("player", player_body(video_id)))
        except Exception as exc:  # noqa: BLE001 - levelling is optional; the stream still plays
            norm.log(f"no loudness for a song: {type(exc).__name__}")
            return None
        with self._lock:
            self._memo[video_id] = value
            self._memo.move_to_end(video_id)
            while len(self._memo) > self.size:
                self._memo.popitem(last=False)
        return value


# ---- quality --------------------------------------------------------------
# The shell's audio quality (prefs.quality, sent as the worker setting
# `quality`): the yt-dlp format the resolver asks for. High is the best opus
# stream, as before (format 251, about 130 to 160 kbps); Normal caps the
# average bitrate near the web's 128 kbps; Low caps it at 70 kbps, which
# picks opus 250 (about 70 kbps; the web's Low is 48), or the smallest
# stream when none is that low. mpv's own fallback (ytdl-format, bin/ytm-mpv
# and the shell) uses the same strings; tests/backend/test_streams.py keeps
# them in step with YtmModel.js and bin/ytm-mpv. The web's 256 kbps "Always high" is not
# offered: the account gets the same opus 251 (docs/DEVELOPMENT.md, development notes).

QUALITIES = ("low", "normal", "high")
QUALITY_FORMATS = {
    "low": "bestaudio[abr<=70]/worstaudio",
    "normal": "bestaudio[abr<=130]/bestaudio",
    "high": FORMAT,
}


def validate_quality(value):
    if value not in QUALITIES:
        raise WorkerError("BAD_REQUEST", f"'quality' must be one of {', '.join(QUALITIES)}")
    return value


def format_for(quality):
    """The yt-dlp format of a quality; FORMAT (high) for None or anything else."""
    return QUALITY_FORMATS.get(quality, FORMAT)


SETTINGS["quality"] = validate_quality


# ---- streaming with the account ----------------------------------------------------
# The shell's prefs.streamAccount, sent as the worker setting streamAccount:
# when true, a lookup with no `account` of its own uses the account's cookies
# (signed out it stays anonymous). YouTube's bot check rarely refuses a
# signed-in lookup, and with Premium it needs no proof tokens; the cost is
# that the account, not only the address, is what YouTube sees fetching.


def validate_stream_account(value):
    if not isinstance(value, bool):
        raise WorkerError("BAD_REQUEST", "'streamAccount' must be true or false")
    return value


SETTINGS["streamAccount"] = validate_stream_account
