import http.cookiejar

import pytest
import requests
from ytmusicapi.exceptions import YTMusicServerError

import ytm
import ytm_auth as auth
import ytm_streams as streams


def cookie_set(sapisid=None):
    """YouTube cookies as Worker.load() holds them (tag "" without SAPISID)."""
    records = [auth.cookie_record(".youtube.com", "PREF", "f6=1")]
    if sapisid:
        records.append(auth.cookie_record(".youtube.com", "SAPISID", sapisid))
    return auth.CookieSet(records)


def signed_in_worker(resolver):
    """A worker whose client sends no cookie header (session tag "") and whose
    cookies.txt holds no session cookie either: the two belong together."""
    worker = ytm.Worker(object(), "ok", resolver=resolver)
    worker.cookies = cookie_set()
    return worker


class FakeYDL:
    created = 0

    def __init__(self, opts, info=None, error=None):
        FakeYDL.created += 1
        self.opts = opts
        self.info = info
        self.error = error
        self.calls = []
        self.cookiejar = http.cookiejar.CookieJar()

    def extract_info(self, url, download=True):
        self.calls.append((url, download))
        if self.error:
            raise self.error
        return self.info


def factory(info=None, error=None):
    made = []

    def make(opts):
        ydl = FakeYDL(opts, info, error)
        made.append(ydl)
        return ydl

    make.made = made
    return make


def test_parse_expiry():
    assert streams.parse_expiry("https://rr1.googlevideo.com/videoplayback?expire=1789100000&id=x") == 1789100000
    assert streams.parse_expiry("https://rr1.googlevideo.com/videoplayback/expire/1789100001/id/x") == 1789100001
    assert streams.parse_expiry("https://example.com/audio", now=1000) == 1000 + streams.DEFAULT_LIFETIME


def test_resolve_returns_url_and_expiry_and_reuses_one_instance(config_dir, monkeypatch):
    monkeypatch.delenv("YTM_STREAM_WITH_ACCOUNT", raising=False)
    make = factory(info={"url": "https://g.googlevideo.com/v?expire=1789100000", "format_id": "251",
                         "acodec": "opus", "abr": 131.4})
    resolver = streams.Resolver(factory=make)
    first = resolver.resolve("abcdefghijk")
    resolver.resolve("bcdefghijkl")
    assert first == {"videoId": "abcdefghijk", "url": "https://g.googlevideo.com/v?expire=1789100000",
                     "expires": 1789100000, "availableAt": None, "format": "251", "codec": "opus",
                     "abr": 131.4, "account": False}
    assert len(make.made) == 1, "yt-dlp is created once per worker"
    ydl = make.made[0]
    assert ydl.calls == [("https://www.youtube.com/watch?v=abcdefghijk", False),
                         ("https://www.youtube.com/watch?v=bcdefghijkl", False)]
    assert ydl.opts["format"] == streams.FORMAT and ydl.opts["skip_download"]


@pytest.mark.parametrize("selected, expected", [(1789090005, 1789090005), (None, 1789090007)])
def test_resolve_returns_stream_availability(selected, expected):
    url = "https://x.googlevideo.com/a?expire=1789100000"
    info = {"available_at": selected, "requested_formats": [
        {"url": url, "available_at": 1789090007}, {}, {"available_at": 1789090006},
    ]}
    if selected is not None:
        info["url"] = url
    worker = ytm.Worker(object(), "none", resolver=streams.Resolver(factory=factory(info=info)))
    result = worker.handle({"id": 1, "method": "resolve", "params": {"videoId": "v"}})["result"]
    assert (result["url"], result["availableAt"]) == (url, expected)


def test_requested_formats_fallback_and_missing_url():
    resolver = streams.Resolver(factory=factory(info={"requested_formats": [{"url": "https://x.googlevideo.com/a?expire=5"}]}))
    assert resolver.resolve("v")["url"] == "https://x.googlevideo.com/a?expire=5"
    with pytest.raises(streams.StreamError) as err:
        streams.Resolver(factory=factory(info={})).resolve("v")
    assert err.value.code == "UPSTREAM"


@pytest.mark.parametrize("message, code, retryable", [
    ("ERROR: [youtube] abc: Video unavailable", "NOT_FOUND", False),
    ("ERROR: [youtube] abc: Private video. Sign in", "NOT_FOUND", False),
    ("ERROR: [youtube] abc: Unable to download API page: timed out", "NETWORK", True),
    ("ERROR: [youtube] abc: Some new signature problem", "UPSTREAM", False),
    ("ERROR: [youtube] abc: Sign in to confirm you’re not a bot. Use --cookies-from-browser", "BOT_CHECK", False),
    ("ERROR: [youtube] abc: Unable to download webpage: HTTP Error 429: Too Many Requests", "BOT_CHECK", False),
])
def test_errors_are_mapped(message, code, retryable):
    with pytest.raises(streams.StreamError) as err:
        streams.Resolver(factory=factory(error=RuntimeError(message))).resolve("abc")
    assert (err.value.code, err.value.retryable) == (code, retryable)
    assert not err.value.message.startswith("ERROR:")


def test_yt_dlp_is_never_given_a_cookie_file():
    """It would read the file whenever it first needs it (a sign-in may have
    replaced it by then) and write it back when it closes."""
    assert "cookiefile" not in streams.Resolver().options()
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5"})
    resolver = streams.Resolver(factory=make)
    resolver.resolve("v", account=True, cookies=cookie_set("sap"))
    account = make.made[0]
    assert "cookiefile" not in account.opts
    assert {c.name: c.value for c in account.cookiejar} == {"PREF": "f6=1", "SAPISID": "sap"}, "in memory"


def test_the_challenge_solver_may_run_on_node_as_well_as_deno():
    """yt-dlp enables only deno by default; Omarchy's yt-dlp brings node instead."""
    opts = streams.Resolver().options()
    assert list(opts["js_runtimes"]) == ["deno", "node"]
    opts["js_runtimes"]["node"]["path"] = "/x"
    assert streams.JS_RUNTIMES["node"] == {}, "each instance gets its own copy"


class FakeResolver:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def resolve(self, video_id, account=None, **kwargs):
        if self.error:
            raise self.error
        return dict(self.result, videoId=video_id, account=bool(account))


def test_warm_loads_ytdlp_once_in_the_background():
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5"})
    resolver = streams.Resolver(factory=make)
    worker = ytm.Worker(object(), "none", resolver=resolver)
    assert worker.handle({"id": 1, "method": "warmStreams"})["ok"]
    assert worker.handle({"id": 2, "method": "warmStreams"})["ok"]
    assert worker.handle({"id": 3, "method": "resolve", "params": {"videoId": "v"}})["ok"]
    assert len(make.made) == 1, "warm-up and resolve share one yt-dlp instance"


def test_warm_is_harmless_without_warm_support():
    worker = ytm.Worker(object(), "none", resolver=FakeResolver({"url": "https://x", "expires": 5}))
    assert worker.handle({"id": 1, "method": "warmStreams"})["ok"]


def test_worker_resolve_method():
    worker = ytm.Worker(object(), "none", resolver=FakeResolver({"url": "https://x", "expires": 5}))
    reply = worker.handle({"id": 1, "method": "resolve", "params": {"videoId": "abc"}})
    assert reply["ok"] and reply["result"]["videoId"] == "abc" and reply["result"]["url"] == "https://x"
    failing = ytm.Worker(object(), "none", resolver=FakeResolver(error=streams.StreamError("NETWORK", "offline", True)))
    error = failing.handle({"id": 2, "method": "resolve", "params": {"videoId": "abc"}})["error"]
    assert (error["code"], error["retryable"]) == ("NETWORK", True)
    assert worker.handle({"id": 3, "method": "resolve", "params": {}})["error"]["code"] == "BAD_REQUEST"


def test_account_flag_selects_the_cookie_instance():
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5"})
    resolver = streams.Resolver(factory=make)
    cookies = cookie_set("sap")
    assert resolver.resolve("v")["account"] is False, "default stays anonymous"
    assert resolver.resolve("v", account=True, cookies=cookies)["account"] is True
    assert resolver.resolve("v", account=False, cookies=cookies)["account"] is False
    assert len(make.made) == 2, "one yt-dlp instance per mode, each built once"
    anonymous, account = make.made
    assert len(anonymous.cookiejar) == 0 and len(account.cookiejar) == 2
    assert len(anonymous.calls) == 2 and len(account.calls) == 1
    resolver.resolve("v", account=True, cookies=cookie_set("another session"))
    assert len(make.made) == 3, "another session's cookies: an instance of its own"


def test_account_flag_without_a_session_falls_back_to_anonymous():
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5"})
    assert streams.Resolver(factory=make).resolve("v", account=True)["account"] is False
    assert len(make.made[0].cookiejar) == 0


def test_worker_passes_the_account_flag():
    worker = signed_in_worker(FakeResolver({"url": "https://x", "expires": 5}))
    reply = worker.handle({"id": 1, "method": "resolve", "params": {"videoId": "abc", "account": True}})
    assert reply["result"]["account"] is True
    bad = worker.handle({"id": 2, "method": "resolve", "params": {"videoId": "abc", "account": "yes"}})
    assert bad["error"]["code"] == "BAD_REQUEST"
    worker.cookies = cookie_set("from a sign-in load() has not taken in")
    changing = worker.handle({"id": 3, "method": "resolve", "params": {"videoId": "abc", "account": True}})
    assert changing["error"]["code"] == "BAD_REQUEST" and "changing" in changing["error"]["message"]


def test_stream_account_setting_makes_lookups_use_the_account():
    worker = signed_in_worker(FakeResolver({"url": "https://x", "expires": 5}))
    assert worker.handle({"id": 1, "method": "resolve", "params": {"videoId": "a"}})["result"]["account"] is False
    assert worker.handle({"id": 2, "method": "configure", "params": {"streamAccount": True}})["ok"]
    assert worker.handle({"id": 3, "method": "resolve", "params": {"videoId": "a"}})["result"]["account"] is True
    explicit = worker.handle({"id": 4, "method": "resolve", "params": {"videoId": "a", "account": False}})
    assert explicit["result"]["account"] is False, "a request's own flag wins"
    bad = worker.handle({"id": 5, "method": "configure", "params": {"streamAccount": "yes"}})
    assert not bad["ok"] or "streamAccount" not in bad["result"].get("settings", {})
    worker.cookies = None  # signed out
    assert worker.handle({"id": 6, "method": "resolve", "params": {"videoId": "a"}})["result"]["account"] is False


class AccountBrokenResolver:
    """Account lookups fail with ``error``; signed-out ones play."""

    def __init__(self, error, anonymous_error=None):
        self.error = error
        self.anonymous_error = anonymous_error
        self.asked = []

    def resolve(self, video_id, account=None, **kwargs):
        self.asked.append(bool(account))
        if account:
            raise self.error
        if self.anonymous_error:
            raise self.anonymous_error
        return {"videoId": video_id, "url": "https://x", "expires": 5, "account": False}


NO_FORMAT = streams.StreamError("NOT_FOUND", "[youtube] a: Requested format is not available")


def ask_stream(worker, video_id="a", **params):
    return worker.handle({"id": 1, "method": "resolve", "params": dict(params, videoId=video_id)})


def test_a_failing_account_lookup_plays_signed_out_for_a_while(monkeypatch):
    resolver = AccountBrokenResolver(NO_FORMAT)
    worker = signed_in_worker(resolver)
    worker.settings = {"streamAccount": True}
    clock = [1000.0]
    monkeypatch.setattr(ytm.time, "time", lambda: clock[0])
    assert ask_stream(worker)["result"]["account"] is False
    assert resolver.asked == [True, False], "the account first, then signed out"
    assert ask_stream(worker)["ok"] and resolver.asked[2:] == [False], "no account try while it is failing"
    clock[0] += ytm.ACCOUNT_RETRY_SECS
    ask_stream(worker)
    assert resolver.asked[3:] == [True, False], "the account is tried again later"
    assert worker.account_streams_down(), "and skipped again after failing again"


def test_the_account_skip_outlasts_the_worker_for_the_same_session(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(ytm.time, "time", lambda: clock[0])
    worker = signed_in_worker(AccountBrokenResolver(NO_FORMAT))
    worker.settings = {"streamAccount": True}
    ask_stream(worker)
    # The worker idles out between songs; the next one loads the same session.
    later = signed_in_worker(AccountBrokenResolver(NO_FORMAT))
    clock[0] += 300
    assert later.remembered_account_failure() == 1000.0
    other = ytm.Worker(object(), "ok", resolver=AccountBrokenResolver(NO_FORMAT))
    other.cookies = cookie_set(sapisid="another")
    assert other.remembered_account_failure() is None, "another session gets its own try"
    clock[0] += ytm.ACCOUNT_RETRY_SECS
    assert later.remembered_account_failure() is None, "and the account is tried again later"



def test_a_sign_in_during_a_failing_lookup_leaves_the_new_session_alone(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(ytm.time, "time", lambda: clock[0])
    resolver = AccountBrokenResolver(NO_FORMAT)
    worker = signed_in_worker(resolver)
    worker.settings = {"streamAccount": True}
    signed_in = resolver.resolve

    def resolve_while_signing_in(video_id, account=None, **kwargs):
        if account:
            worker.cookies = cookie_set(sapisid="new")  # load() took in another session meanwhile
        return signed_in(video_id, account=account, **kwargs)

    resolver.resolve = resolve_while_signing_in
    assert ask_stream(worker)["result"]["account"] is False, "the song still plays"
    assert worker.account_streams_failed is None, "the new session gets its own try"
    assert worker.remembered_account_failure() is None and not ytm.account_failure_path().exists()


@pytest.mark.parametrize("kind", ["fifo", "link", "large"])
def test_a_retry_file_that_is_not_a_small_regular_file_is_ignored(monkeypatch, tmp_path, kind):
    import os

    clock = [1000.0]
    monkeypatch.setattr(ytm.time, "time", lambda: clock[0])
    worker = signed_in_worker(AccountBrokenResolver(NO_FORMAT))
    path = ytm.account_failure_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    record = ytm.json.dumps({"at": 1000.0, "session": worker.cookies.tag})
    if kind == "fifo":
        os.mkfifo(path)  # an open for reading would wait for a writer forever
    elif kind == "link":
        (tmp_path / "elsewhere.json").write_text(record)
        path.symlink_to(tmp_path / "elsewhere.json")
    else:
        path.write_text(record + " " * 5000)
    assert worker.remembered_account_failure() is None

def test_an_upload_never_falls_back_to_signed_out():
    resolver = AccountBrokenResolver(NO_FORMAT)
    worker = signed_in_worker(resolver)
    assert ask_stream(worker, account=True)["error"]["code"] == "NOT_FOUND"
    assert resolver.asked == [True] and worker.account_streams_failed is None


def test_no_fallback_for_a_bot_check_or_when_signed_out_fails_too():
    resolver = AccountBrokenResolver(streams.StreamError("BOT_CHECK", "Sign in to confirm you're not a bot"))
    worker = signed_in_worker(resolver)
    worker.settings = {"streamAccount": True}
    assert ask_stream(worker)["error"]["code"] == "BOT_CHECK" and resolver.asked == [True]
    resolver = AccountBrokenResolver(NO_FORMAT, anonymous_error=streams.StreamError("NOT_FOUND", "Video unavailable"))
    worker = signed_in_worker(resolver)
    worker.settings = {"streamAccount": True}
    error = ask_stream(worker)["error"]
    assert error["message"] == NO_FORMAT.message and resolver.asked == [True, False]
    assert worker.account_streams_failed is None, "the account is tried again next time"


def test_forget_account_drops_only_the_cookie_instances():
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5"})
    resolver = streams.Resolver(factory=make)
    resolver.resolve("v")
    resolver.resolve("v", account=True, cookies=cookie_set("sap"))
    resolver.forget_account()
    resolver.resolve("v")
    resolver.resolve("v", account=True, cookies=cookie_set("sap"))
    assert len(make.made) == 3, "the anonymous instance is kept, the account one built again"


# ---- loudness ---------------------------------------------------------------------
# With the worker setting normalize "youtube", resolve also answers the song's
# loudnessDb from its raw player response (one request through the account
# client), memoised per video. The responses below copy the shape YouTube
# sent live (Karma Police: audioConfig loudnessDb -1.43, formats -1.44).


def player_response(loudness=-1.4300003, formats=-1.4399996):
    response = {
        "playabilityStatus": {"status": "OK"},
        "videoDetails": {"videoId": "nbCOAPR33ME", "title": "Karma Police"},
        "streamingData": {"adaptiveFormats": [
            {"itag": 137, "mimeType": "video/mp4; codecs=\"avc1.640028\"", "loudnessDb": 99.0},
            {"itag": 251, "mimeType": "audio/webm; codecs=\"opus\"", "loudnessDb": formats},
        ]},
    }
    if loudness is not None:
        response["playerConfig"] = {"audioConfig": {
            "loudnessDb": loudness, "perceptualLoudnessDb": -8.43, "enablePerFormatLoudness": True,
            "trackAbsoluteLoudnessLkfs": -8.43, "loudnessTargetLkfs": -7}}
    return response


class PlayerClient:
    """A ytmusicapi client whose raw requests answer `answers` in turn (an
    exception is raised)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def _send_request(self, endpoint, body, additionalParams=""):
        self.requests.append((endpoint, body))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def stream_worker(client):
    resolver = streams.Resolver(factory=factory(info={"url": "https://x.googlevideo.com/a?expire=5", "format_id": "251"}))
    return ytm.Worker(client, "ok", resolver=resolver)


def resolve(worker, video_id="nbCOAPR33ME"):
    return worker.handle({"id": 1, "method": "resolve", "params": {"videoId": video_id}})


def test_loudness_only_when_normalize_is_youtube():
    client = PlayerClient(player_response())
    worker = stream_worker(client)
    plain = resolve(worker)
    assert plain["ok"] and "loudnessDb" not in plain["result"] and client.requests == []
    for mode in ("off", "dynamic"):
        assert worker.handle({"id": 2, "method": "configure", "params": {"normalize": mode}})["ok"]
        assert "loudnessDb" not in resolve(worker)["result"] and client.requests == []
    reply = worker.handle({"id": 3, "method": "configure", "params": {"normalize": "youtube"}})
    assert reply["result"] == {"settings": {"normalize": "youtube"}, "ignored": [], "reloaded": False}
    result = resolve(worker)["result"]
    assert result["loudnessDb"] == pytest.approx(-1.43, abs=0.001) and result["url"] == "https://x.googlevideo.com/a?expire=5"
    (endpoint, body), = client.requests
    assert endpoint == "player" and body["video_id"] == "nbCOAPR33ME"
    stamp = body["playbackContext"]["contentPlaybackContext"]["signatureTimestamp"]
    assert isinstance(stamp, int) and stamp > 19000, "get_song's body: days since the epoch, less one"


def test_normalize_setting_is_validated():
    worker = stream_worker(PlayerClient(player_response()))
    for bad in ("loud", True, None, 1):
        error = worker.handle({"id": 1, "method": "configure", "params": {"normalize": bad}})["error"]
        assert error["code"] == "BAD_REQUEST"
    assert ytm.SETTINGS["normalize"] is streams.validate_normalize
    assert "normalize" not in ytm.CLIENT_SETTINGS, "levelling never rebuilds the client or clears the cache"


def test_loudness_is_memoised_per_video_least_recently_used_out():
    client = PlayerClient(player_response(loudness=2.5))
    memo = streams.Loudness(size=2)
    assert memo.get(client, "a") == 2.5 and memo.get(client, "a") == 2.5
    assert len(client.requests) == 1, "asked once per video"
    memo.get(client, "b")
    memo.get(client, "a")  # a is now the most recently used
    memo.get(client, "c")  # b goes
    assert len(memo) == 2 and len(client.requests) == 3
    memo.get(client, "a")
    assert len(client.requests) == 3, "a stayed"
    memo.get(client, "b")
    assert len(client.requests) == 4, "b was dropped and is asked again"
    assert streams.LOUDNESS_MEMO == 500 and streams.Resolver().loudness.size == 500


def test_worker_memo_spans_requests():
    client = PlayerClient(player_response(loudness=3.0))
    worker = stream_worker(client)
    worker.handle({"id": 1, "method": "configure", "params": {"normalize": "youtube"}})
    assert resolve(worker)["result"]["loudnessDb"] == 3.0
    assert resolve(worker)["result"]["loudnessDb"] == 3.0
    assert len(client.requests) == 1


def test_loudness_is_null_when_youtube_gives_none():
    assert streams.loudness_db(player_response(loudness=None, formats=-5.53)) == pytest.approx(-5.53)
    assert streams.loudness_db(player_response(loudness=None, formats=None)) is None
    assert streams.loudness_db({"playabilityStatus": {"status": "UNPLAYABLE"}}) is None
    assert streams.loudness_db({"playerConfig": {"audioConfig": {"loudnessDb": "loud"}}}) is None
    assert streams.loudness_db({"playerConfig": {"audioConfig": {"loudnessDb": True}}}) is None
    assert streams.loudness_db(None) is None
    client = PlayerClient({"playabilityStatus": {"status": "OK"}})
    worker = stream_worker(client)
    worker.handle({"id": 1, "method": "configure", "params": {"normalize": "youtube"}})
    reply = resolve(worker)
    assert reply["ok"] and reply["result"]["loudnessDb"] is None
    resolve(worker)
    assert len(client.requests) == 1, "an answer without loudness is kept too"


@pytest.mark.parametrize("failure", [
    requests.exceptions.ConnectionError("offline"),
    requests.exceptions.Timeout("slow"),
    YTMusicServerError("Server returned HTTP 429: Too Many Requests."),
    KeyError("playerConfig"),
    ValueError("not JSON"),
])
def test_loudness_never_fails_the_resolve(failure):
    client = PlayerClient(failure, player_response(loudness=1.25))
    worker = stream_worker(client)
    worker.handle({"id": 1, "method": "configure", "params": {"normalize": "youtube"}})
    reply = resolve(worker)
    assert reply["ok"] and reply["result"]["url"] == "https://x.googlevideo.com/a?expire=5"
    assert reply["result"]["loudnessDb"] is None
    assert resolve(worker)["result"]["loudnessDb"] == 1.25, "a failure is not kept: the next resolve asks again"
    assert len(client.requests) == 2


def test_a_failed_stream_asks_no_loudness():
    client = PlayerClient(player_response())
    resolver = streams.Resolver(factory=factory(error=RuntimeError("ERROR: Video unavailable")))
    worker = ytm.Worker(client, "ok", resolver=resolver)
    worker.handle({"id": 1, "method": "configure", "params": {"normalize": "youtube"}})
    assert resolve(worker)["error"]["code"] == "NOT_FOUND"
    assert client.requests == []


# ---- quality ------------------------------------------------------------------------
# The worker setting `quality` (prefs.quality) picks the resolver's format;
# the shell gives mpv's own fallback (ytdl-format) the same strings.


def test_quality_formats():
    assert streams.QUALITIES == ("low", "normal", "high")
    assert streams.QUALITY_FORMATS == {"low": "bestaudio[abr<=70]/worstaudio",
                                       "normal": "bestaudio[abr<=130]/bestaudio",
                                       "high": "bestaudio[acodec=opus]/bestaudio/best"}
    assert streams.format_for("high") == streams.FORMAT == streams.format_for(None) == streams.format_for("x")
    assert streams.format_for("low") == "bestaudio[abr<=70]/worstaudio"


def test_quality_formats_match_the_shell():
    from conftest import ROOT

    model = (ROOT / "YtmModel.js").read_text()
    for quality, fmt in streams.QUALITY_FORMATS.items():
        assert f'{quality}: "{fmt}"' in model, f"YtmModel.js QUALITY_FORMATS.{quality}"


def test_mpv_runs_no_ytdlp_and_gets_no_cookies():
    """yt-dlp under mpv would put each video id on a command line every local
    account can read, and would need the session's cookies."""
    from conftest import ROOT

    player = (ROOT / "bin" / "ytm-mpv").read_text()
    args = player[player.index("local -a args=("):player.index('exec mpv "${args[@]}"')]
    assert "--ytdl=no" in args
    assert "cookies" not in args and "ytdl-raw-options" not in args and "--ytdl-format" not in args
    script = (ROOT / "mpv" / "ytm-streams.lua").read_text()
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("--"))
    assert "subprocess" not in code and "yt-dlp" not in code, "the stream script starts no process"


def test_mpv_checks_tls_certificates():
    """mpv's own default is not to check them (SECURITY-RULES.md, rule 4)."""
    from conftest import ROOT

    player = (ROOT / "bin" / "ytm-mpv").read_text()
    args = player[player.index("local -a args=("):player.index('exec mpv "${args[@]}"')]
    assert "--tls-verify=yes" in args and "--tls-verify=no" not in player


def test_each_quality_has_its_own_instance_and_format(config_dir, monkeypatch):
    monkeypatch.delenv("YTM_STREAM_WITH_ACCOUNT", raising=False)
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5", "format_id": "249", "abr": 50.1})
    resolver = streams.Resolver(factory=make)
    resolver.resolve("v")
    resolver.resolve("v", quality="low")
    resolver.resolve("w", quality="low")
    resolver.resolve("v", quality="high")
    assert [y.opts["format"] for y in make.made] == [streams.FORMAT, "bestaudio[abr<=70]/worstaudio"]
    assert [len(y.calls) for y in make.made] == [2, 2]
    resolver.warm("normal")
    assert make.made[-1].opts["format"] == "bestaudio[abr<=130]/bestaudio" and len(make.made) == 3


class QualityResolver(FakeResolver):
    def __init__(self):
        super().__init__({"url": "https://x", "expires": 5})
        self.asked = []

    def resolve(self, video_id, account=None, quality=None, **kwargs):
        self.asked.append(quality)
        return super().resolve(video_id, account)


def test_worker_resolves_at_the_quality_set():
    resolver = QualityResolver()
    worker = ytm.Worker(object(), "none", resolver=resolver)
    assert worker.handle({"id": 1, "method": "resolve", "params": {"videoId": "abc"}})["ok"]
    reply = worker.handle({"id": 2, "method": "configure", "params": {"quality": "low"}})
    assert reply["result"] == {"settings": {"quality": "low"}, "ignored": [], "reloaded": False}
    assert "quality" not in ytm.CLIENT_SETTINGS, "quality never rebuilds the client or clears the cache"
    worker.handle({"id": 3, "method": "resolve", "params": {"videoId": "abc"}})
    worker.handle({"id": 4, "method": "resolve", "params": {"videoId": "abc", "quality": "normal"}})
    worker.handle({"id": 5, "method": "configure", "params": {"quality": "high"}})
    worker.handle({"id": 6, "method": "resolve", "params": {"videoId": "abc"}})
    assert resolver.asked == [None, "low", "normal", None], "high is the resolver's default (no argument)"
    bad = worker.handle({"id": 7, "method": "resolve", "params": {"videoId": "abc", "quality": "best"}})
    assert bad["error"]["code"] == "BAD_REQUEST" and resolver.asked[-1] is None and len(resolver.asked) == 4
    for value in ("ultra", None, 1):
        assert worker.handle({"id": 8, "method": "configure", "params": {"quality": value}})["error"]["code"] == "BAD_REQUEST"


def test_warm_up_loads_the_instance_for_the_quality_set():
    class WarmResolver(QualityResolver):
        def __init__(self):
            super().__init__()
            self.warmed = []

        def warm(self, quality=None):
            self.warmed.append(quality)

    resolver = WarmResolver()
    worker = ytm.Worker(object(), "none", resolver=resolver)
    assert worker.handle({"id": 1, "method": "warmStreams"})["ok"]
    worker.wait_for_warm()
    assert worker.handle({"id": 2, "method": "configure", "params": {"quality": "low"}})["ok"]
    assert worker.handle({"id": 3, "method": "warmStreams"})["ok"]
    worker.wait_for_warm()
    assert worker.handle({"id": 4, "method": "configure", "params": {"quality": "high"}})["ok"]
    assert worker.handle({"id": 5, "method": "warmStreams"})["ok"]
    worker.wait_for_warm()
    assert resolver.warmed == [None, "low", None], "high (and none set) warms the default instance"


# ---- uploads ------------------------------------------------------------------------------
# An uploaded song plays only as the account. The shell asks resolve with
# account true for tracks of kind "upload"; the worker answers from the
# yt-dlp instance that reads the session's cookies (F1's account mode),
# at the audio quality set, while other songs keep the anonymous one.


def test_upload_items_resolve_with_the_account_instance():
    make = factory(info={"url": "https://x.googlevideo.com/a?expire=5", "format_id": "141", "acodec": "mp4a.40.2"})
    worker = signed_in_worker(streams.Resolver(factory=make))
    song = worker.handle({"id": 1, "method": "resolve", "params": {"videoId": "pubsong0001"}})
    upload = worker.handle({"id": 2, "method": "resolve", "params": {"videoId": "upsong00001", "account": True}})
    assert song["ok"] and upload["ok"]
    assert song["result"]["account"] is False and upload["result"]["account"] is True
    anonymous, account = make.made
    assert len(anonymous.cookiejar) == 0 and len(account.cookiejar) == 1
    assert account.calls == [(streams.WATCH_URL + "upsong00001", False)]
    assert anonymous.calls == [(streams.WATCH_URL + "pubsong0001", False)]
    # At another quality an upload still streams as the account.
    assert worker.handle({"id": 3, "method": "configure", "params": {"quality": "low"}})["ok"]
    low = worker.handle({"id": 4, "method": "resolve", "params": {"videoId": "upsong00002", "account": True}})
    assert low["result"]["account"] is True
    assert len(make.made[-1].cookiejar) == 1
    assert make.made[-1].opts["format"] == streams.QUALITY_FORMATS["low"]


