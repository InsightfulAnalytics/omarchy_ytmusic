"""Where the plugin keeps its YouTube Music session, and how it gets one.

The session lives outside the plugin repository in ``~/.config/omarchy-ytmusic``
(0700), overridable with ``YTM_CONFIG_DIR``:

- ``browser.json`` (0600): ytmusicapi browser-auth headers
- ``cookies.txt``  (0600): the same session for yt-dlp/mpv (Netscape format)
- ``account.json`` (0600): display name/handle/photo only, no secrets; the
  shell reads this one to know whether you are signed in
- ``identity.json`` (0600): which identity of the session the worker
  acts as (a brand account's pageId, a Google login's index), no names;
  absent for the session's own account

Default sign-in imports the session cookies straight from a Chromium profile.
Pasting request headers is the fallback; it goes through the clipboard, whose
history Omarchy stores in plain text.
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

import ytm_normalize as norm

CHROMIUM_PROFILES = (
    Path.home() / ".config/chromium/Default",
)
# Google Chrome's config dir: `bin/ytm auth` tries Chrome when Chromium has no
# YouTube session, but only where Chrome is installed.
CHROME_CONFIG = Path.home() / ".config/google-chrome"
SESSION_FILES = ("browser.json", "cookies.txt", "account.json")
REQUIRED_COOKIE = "__Secure-3PAPISID"
IDENTITY_FILE = "identity.json"


class AuthError(Exception):
    pass


def config_dir():
    return Path(os.environ.get("YTM_CONFIG_DIR") or Path.home() / ".config/omarchy-ytmusic")


def browser_path():
    return config_dir() / "browser.json"


def cookies_path():
    return config_dir() / "cookies.txt"


def account_path():
    return config_dir() / "account.json"


def identity_path():
    return config_dir() / IDENTITY_FILE


def ensure_config_dir():
    path = config_dir()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


_session_lock_depth = threading.local()


@contextlib.contextmanager
def session_lock():
    """Held while the session files are read together (Worker.load) or
    change (a sign-in's swap, a sign-out, a switch's identity.json, a prune
    of cookies.txt, the visitor id), across processes (the worker, the
    CLI): one never interleaves with another. An flock on a file in the
    0700 config folder; reentrant within a thread (a second flock on a new
    descriptor would wait for the first)."""
    if getattr(_session_lock_depth, "n", 0):
        _session_lock_depth.n += 1
        try:
            yield
        finally:
            _session_lock_depth.n -= 1
        return
    import fcntl

    directory = ensure_config_dir()
    fd = os.open(directory / ".session.lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _session_lock_depth.n = 1
        yield
    finally:
        _session_lock_depth.n = 0
        os.close(fd)


def write_private(path, text):
    previous = os.umask(0o077)
    try:
        tmp = Path(f"{path}.tmp")
        tmp.write_text(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        os.umask(previous)


def _ytmusic_class():
    from ytmusicapi import YTMusic

    return YTMusic


_anonymous = None
_anonymous_located = {}
_anonymous_lock = threading.Lock()


def anonymous_client(factory=None, settings=None):
    """A signed-out English client, built on first use and then reused.

    Fixtures are recorded with it (so they can never hold the account's
    library), and it serves what YouTube only answers without a session.
    ``settings``: the worker's client settings; with a content location
    the client is one of its own for that location, reused too
    (search as you type reads in the location the account's searches use).
    """
    global _anonymous
    kwargs = _client_kwargs(settings)
    with _anonymous_lock:
        if kwargs:
            client = _anonymous_located.get(kwargs["location"])
            if client is None:
                make = factory or _ytmusic_class()
                client = _anonymous_located[kwargs["location"]] = make(language="en", **kwargs)
            return client
        if _anonymous is None:
            make = factory or _ytmusic_class()
            _anonymous = make(language="en")
        return _anonymous


def load_client(factory=None, settings=None, identity=None):
    """Return ``(client, state)`` with state ``"ok"``, ``"none"`` or ``"invalid"``.

    ``settings`` are the worker's client settings (``location``, passed
    to YTMusic when ytmusicapi supports it). ``identity`` (``read_identity()``)
    makes a signed-in client act as a brand account (``user=pageId``) and/or
    another Google login of the session (its ``X-Goog-AuthUser``, set in
    memory only: browser.json is never rewritten).
    """
    make = factory or _ytmusic_class()
    kwargs = _client_kwargs(settings)
    path = browser_path()
    if not path.exists():
        return make(**kwargs), "none"
    page_id = (identity or {}).get("pageId")
    if page_id:
        kwargs["user"] = page_id
    try:
        client = make(str(path), **kwargs)
    except Exception as exc:  # noqa: BLE001 - any failure means the file is unusable
        norm.log(f"saved session is unusable ({type(exc).__name__}); continuing signed out")
        return make(**_client_kwargs(settings)), "invalid"
    auth_user = (identity or {}).get("authUser")
    if auth_user is not None:
        set_auth_user(client, auth_user)
    remember_visitor_id(path, client)
    return client, "ok"


def _client_kwargs(settings):
    """YTMusic keyword arguments for the client settings ytmusicapi accepts."""
    location = (settings or {}).get("location")
    if not location:
        return {}
    from ytmusicapi.constants import SUPPORTED_LOCATIONS

    return {"location": location} if location in SUPPORTED_LOCATIONS else {}


def set_auth_user(client, auth_user):
    """Send ``client``'s requests as Google login ``auth_user`` of the session."""
    headers = getattr(client, "_auth_headers", None)
    if headers is not None:
        headers["x-goog-authuser"] = str(int(auth_user))


def session_auth_user(client):
    """The Google login index ``client`` sends (``X-Goog-AuthUser``), 0 when unset."""
    headers = getattr(client, "_auth_headers", None) or {}
    try:
        value = headers.get("x-goog-authuser")
        return int(value) if value is not None else 0
    except (TypeError, ValueError, AttributeError):
        return 0


def cookie_header_tag(cookie):
    """session_tag_of the cookies in a Cookie header ("a=1; b=2")."""
    jar = {}
    for part in str(cookie or "").split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name and value:
            jar.setdefault(name, value)
    return session_tag_of(jar)


def saved_session_tag():
    """The session tag of the Cookie header browser.json holds now; None
    without a readable file."""
    try:
        saved = json.loads(browser_path().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(saved, dict):
        return None
    return cookie_header_tag(next((v for k, v in saved.items() if k.lower() == "cookie"), ""))


def saved_auth_user():
    """The Google login index the saved session was imported as (browser.json's
    x-goog-authuser; ``ytm auth --authuser N``), 0 when unknown."""
    try:
        saved = json.loads(browser_path().read_text())
        value = next((v for k, v in saved.items() if k.lower() == "x-goog-authuser"), 0)
        return int(value)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


# ---- identity ---------------------------------------------------------------
# Which identity of the saved session the worker acts as. Written by the
# worker's switchAccount, read at every client build; no names, only ids.

PAGE_ID = re.compile(r"[0-9]{1,40}")
AUTH_USER_MAX = 9


def checked_identity(page_id=None, auth_user=None):
    """A checked identity dict, or None for the session's own account.

    ``page_id``: a brand account's numeric pageId; ``auth_user``: a Google
    login index (0 to AUTH_USER_MAX). Raises ValueError on anything else.
    """
    if page_id is not None and not (isinstance(page_id, str) and PAGE_ID.fullmatch(page_id)):
        raise ValueError("pageId must be a brand account's numeric id")
    if auth_user is not None and (isinstance(auth_user, bool) or not isinstance(auth_user, int)
                                  or not 0 <= auth_user <= AUTH_USER_MAX):
        raise ValueError(f"authUser must be a whole number from 0 to {AUTH_USER_MAX}")
    if page_id is None and auth_user is None:
        return None
    return {"pageId": page_id, "authUser": auth_user}


def read_identity():
    """The saved identity (see ``checked_identity()``), None when none or unreadable."""
    try:
        saved = json.loads(identity_path().read_text())
        return checked_identity(saved.get("pageId"), saved.get("authUser"))
    except (OSError, ValueError, AttributeError):
        return None


def save_identity(chosen):
    """Keep ``chosen`` (a ``checked_identity()`` dict or None) in identity.json, 0600;
    the session's own account removes the file."""
    with session_lock():
        if not chosen:
            identity_path().unlink(missing_ok=True)
            return
        record = {"version": 1, "pageId": chosen.get("pageId"), "authUser": chosen.get("authUser")}
        write_private(identity_path(), json.dumps(record, sort_keys=True) + "\n")


# ---- end identity ------------------------------------------------------------


def remember_visitor_id(path, client):
    """Save the visitor id ytmusicapi fetched into browser.json.

    Without one in the headers, ytmusicapi fetches it over the network on every
    start (~0.8 s), which would delay the worker's first answer.
    """
    try:
        visitor_id = (getattr(client, "headers", None) or {}).get("X-Goog-Visitor-Id")
        sent = str((getattr(client, "_auth_headers", None) or {}).get("cookie") or "")
    except AttributeError:
        return
    if not visitor_id:
        return
    # Under the session lock, and only into the session the client was made
    # from: a sign-in that swapped browser.json meanwhile keeps its own.
    with session_lock():
        try:
            saved = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return
        if not isinstance(saved, dict) or any(key.lower() == "x-goog-visitor-id" for key in saved):
            return
        if sent and str(saved.get("cookie") or "") != sent:
            return
        saved["x-goog-visitor-id"] = visitor_id
        write_private(Path(path), json.dumps(saved, indent=4, sort_keys=True) + "\n")


def whoami():
    try:
        return json.loads(account_path().read_text())
    except (OSError, ValueError):
        return None


def logout():
    removed = []
    with session_lock():
        for name in (*SESSION_FILES, IDENTITY_FILE):  # the identity goes with the session
            path = config_dir() / name
            if path.exists():
                path.unlink()
                removed.append(name)
    return removed


# ---- cookie formats -------------------------------------------------------


def cookie_record(domain, name, value, path="/", secure=True, expires=0):
    return {"domain": domain, "path": path or "/", "secure": bool(secure),
            "expires": int(expires or 0), "name": name, "value": value or ""}


def youtube_domain(domain):
    """Whether a cookie of ``domain`` belongs to YouTube (cookies.txt keeps
    only those: yt-dlp's YouTube sign-in needs no other, and a .google.com
    cookie would open the rest of the Google account)."""
    host = str(domain or "").lower().lstrip(".")
    return host == "youtube.com" or host.endswith(".youtube.com")


# The cookies that name a Google sign-in session, most specific first. They
# stay put while the session lasts (the *PSIDTS ones rotate) and every
# account signed in elsewhere (another browser profile) has others.
SESSION_COOKIES = ("SAPISID", "__Secure-3PAPISID", "SID", "__Secure-3PSID")


def session_tag_of(jar):
    """A short hash of the sign-in session ``jar`` (name -> value) belongs to,
    "" without one of SESSION_COOKIES."""
    value = next((jar[name] for name in SESSION_COOKIES if jar.get(name)), None)
    if value is None:
        return ""
    return hashlib.sha256(b"ytm-session\0" + str(value).encode()).hexdigest()[:12]


class CookieSet:
    """YouTube's cookies from cookies.txt, read once (Worker.load) and held
    in memory: ``records`` (cookie_record dicts) and the session ``tag``."""

    def __init__(self, records):
        self.records = records
        self.tag = session_tag_of({r["name"]: r["value"] for r in records if youtube_domain(r["domain"])})


def read_cookie_set(path=None):
    """cookies.txt's YouTube cookies as a CookieSet; None without any."""
    path = path or cookies_path()
    try:
        text = path.read_text()
    except OSError:
        return None
    records = []
    for line in text.splitlines():
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7 or not youtube_domain(fields[0]):
            continue
        domain, _flag, cookie_path, secure, expires, name, value = fields
        try:
            expiry = int(expires or 0)
        except ValueError:
            expiry = 0
        records.append(cookie_record(domain, name, value, cookie_path, secure == "TRUE", expiry))
    return CookieSet(records) if records else None


def prune_cookie_file(path=None):
    """Drop every non-YouTube cookie from cookies.txt (one written before
    cookies.txt kept YouTube's only); True when it was rewritten."""
    path = path or cookies_path()
    if not path.exists():
        return False
    # Under the session lock: a sign-in swapping cookies.txt in meanwhile
    # would otherwise get the old session's cookies written back over it.
    with session_lock():
        try:
            text = path.read_text()
        except OSError:
            return False
        lines = text.splitlines()
        kept = [line for line in lines
                if not line.strip() or line.startswith("#") or youtube_domain(line.split("\t", 1)[0])]
        if len(kept) == len(lines):
            return False
        write_private(path, "\n".join(kept) + "\n")
    return True


def cookies_txt(cookies):
    """Netscape cookie file, as read by yt-dlp's ``--cookies``."""
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        lines.append("\t".join([
            c["domain"],
            "TRUE" if c["domain"].startswith(".") else "FALSE",
            c["path"],
            "TRUE" if c["secure"] else "FALSE",
            str(c["expires"]),
            c["name"],
            c["value"],
        ]))
    return "\n".join(lines) + "\n"


def cookies_from_header(header):
    """Records for ``.youtube.com`` from a ``name=value; name=value`` header."""
    out = []
    for part in (header or "").split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name:
            out.append(cookie_record(".youtube.com", name, value))
    return out


def headers_raw(cookie_header, authuser=0):
    """Request headers in the form ``ytmusicapi.setup(headers_raw=...)`` expects.

    The SAPISIDHASH value is a placeholder: ytmusicapi only uses it to detect
    browser auth and recomputes the real one for every request.
    """
    return "\n".join([
        "accept: */*",
        "authorization: SAPISIDHASH 0_placeholder",
        "content-type: application/json",
        f"cookie: {cookie_header}",
        f"x-goog-authuser: {authuser}",
        "x-origin: https://music.youtube.com",
    ])


def _setup_browser_json(path, raw):
    import ytmusicapi

    previous = os.umask(0o077)
    try:
        ytmusicapi.setup(filepath=str(path), headers_raw=raw)
    finally:
        os.umask(previous)
    os.chmod(path, 0o600)


# ---- sign-in ----------------------------------------------------------------


def commit_session(write_browser, cookies, method, factory=None):
    """Write and verify a new session in a private temp dir, then swap it in.

    A session that fails verification never replaces the one already saved.
    ``cookies`` may be ``None`` to derive cookies.txt from browser.json.
    """
    directory = ensure_config_dir()
    staging = Path(tempfile.mkdtemp(prefix=".new-", dir=directory))
    try:
        write_browser(staging / "browser.json")
        if cookies is None:
            header = json.loads((staging / "browser.json").read_text()).get("cookie", "")
            cookies = cookies_from_header(header)
        write_private(staging / "cookies.txt", cookies_txt(cookies))
        make = factory or _ytmusic_class()
        try:
            client = make(str(staging / "browser.json"))
            info = client.get_account_info()
        except Exception as exc:  # noqa: BLE001
            raise AuthError(f"YouTube Music did not accept this session ({type(exc).__name__}: {exc})") from exc
        remember_visitor_id(staging / "browser.json", client)
        account = norm.account(info)
        account.update({"method": method, "createdAt": int(time.time())})
        write_private(staging / "account.json", json.dumps(account, indent=2) + "\n")
        # A new session starts as its own account (the brand accounts and
        # logins of the old one may not be its own): the identity goes
        # first, so no load ever pairs the new session with the old one.
        with session_lock():
            identity_path().unlink(missing_ok=True)
            for name in SESSION_FILES:
                os.chmod(staging / name, 0o600)
                os.replace(staging / name, directory / name)
        return account
    finally:
        shutil.rmtree(staging, ignore_errors=True)


class _QuietLogger:
    def debug(self, message, **kwargs):
        pass

    def info(self, message, **kwargs):
        pass

    def warning(self, message, **kwargs):
        norm.log(f"yt-dlp: {message}")

    def error(self, message, **kwargs):
        norm.log(f"yt-dlp: {message}")


def find_profile(browser, profile=None):
    if profile:
        return str(Path(profile).expanduser())
    if browser == "chromium":
        for candidate in CHROMIUM_PROFILES:
            if (candidate / "Cookies").exists() or (candidate / "Network" / "Cookies").exists():
                return str(candidate)
    return None


@contextlib.contextmanager
def browser_keyring_view(application):
    """Show yt-dlp only the keyring items it should see while it looks for a browser's key.

    yt-dlp walks every item in the default collection and takes the first one
    labelled "<Browser> Safe Storage". Two things on an ordinary desktop break
    that walk:

    - gnome-keyring lists the per-app keys of xdg-desktop-portal's Secret
      portal (schema ``org.freedesktop.portal.Secret``, e.g. "Application key
      for com.google.Chrome") but answers every other client's read of them
      with "Item does not exist", which crashes the walk.
    - Electron apps such as VS Code keep their own key under the same
      "Chromium Safe Storage" label, told apart only by the ``application``
      attribute, so yt-dlp can take the wrong key and decrypt nothing.

    Hidden items are skipped. Among items that share a label, the ones whose
    ``application`` attribute is ``application`` win when there are any.
    """
    try:
        from secretstorage import item as ss_item
        from secretstorage.collection import Collection
        from secretstorage.exceptions import ItemNotFoundException
    except ImportError:
        yield
        return

    original = Collection.get_all_items

    def get_all_items(self):
        visible = []
        for path in self._collection.get_property("Items"):
            try:
                item = ss_item.Item(self.connection, path, self.session)
                visible.append((item, item.get_label(), item.get_attributes().get("application")))
            except ItemNotFoundException:
                continue
        owned = {label for _, label, app in visible if app == application}
        for item, label, app in visible:
            if label in owned and app != application:
                continue
            yield item

    Collection.get_all_items = get_all_items
    try:
        yield
    finally:
        Collection.get_all_items = original

def import_from_browser(browser="chromium", profile=None, authuser=0, keyring="GNOMEKEYRING",
                        factory=None, extractor=None):
    """Sign in with the YouTube cookies of a local browser profile."""
    header, file_cookies = browser_session(browser, profile, keyring, extractor)
    raw = headers_raw(header, authuser)
    return commit_session(lambda path: _setup_browser_json(path, raw), file_cookies,
                          f"browser:{browser}", factory)


def browser_session(browser="chromium", profile=None, keyring="GNOMEKEYRING", extractor=None):
    """The Cookie header and cookies.txt records of a browser profile's YouTube session."""
    profile = find_profile(browser, profile)
    if browser == "chromium" and not profile:
        raise AuthError("no Chromium profile found; pass --from-browser chromium:/path/to/profile")
    if extractor is None:
        from yt_dlp.cookies import extract_cookies_from_browser as extractor
    with browser_keyring_view(browser):
        jar = extractor(browser, profile=profile, logger=_QuietLogger(), keyring=keyring)
    youtube = [c for c in jar if c.domain.endswith("youtube.com")]
    if REQUIRED_COOKIE not in {c.name for c in youtube}:
        raise AuthError("that profile is not signed in to YouTube (open music.youtube.com there and sign in)")
    header = "; ".join(f"{c.name}={c.value}" for c in youtube
                       if c.domain in (".youtube.com", "youtube.com", "music.youtube.com"))
    file_cookies = [cookie_record(c.domain, c.name, c.value, c.path, c.secure, c.expires)
                    for c in jar if youtube_domain(c.domain)]
    return header, file_cookies


def renew_from_browser(extractor=None):
    """Copy the browser's current cookies into a session signed in from it.

    Google rotates a session's short-lived cookies (*PSIDTS, *SIDCC) and soon
    refuses the old values. The browser keeps up as it browses; the copy saved
    at sign-in doesn't. Only the same sign-in (the same session tag) is copied,
    so the account, the identity and the cache stay as they are. True when the
    saved session now holds the browser's cookies.
    """
    method = str((whoami() or {}).get("method") or "")
    if not method.startswith("browser:"):
        return False
    try:
        header, file_cookies = browser_session(method.partition(":")[2], extractor=extractor)
    except Exception as exc:  # noqa: BLE001 - no browser session to renew from
        norm.log(f"could not renew the session from the browser: {type(exc).__name__}")
        return False
    tag = cookie_header_tag(header)
    with session_lock():
        try:
            saved = json.loads(browser_path().read_text())
        except (OSError, ValueError):
            return False
        key = next((k for k in saved if k.lower() == "cookie"), None) if isinstance(saved, dict) else None
        if key is None or not tag or cookie_header_tag(saved[key]) != tag:
            return False
        if saved[key] != header:
            saved[key] = header
            write_private(browser_path(), json.dumps(saved, indent=4, sort_keys=True) + "\n")
            write_private(cookies_path(), cookies_txt(file_cookies))
    return True


def import_from_headers(raw, factory=None):
    """Sign in with pasted request headers of a music.youtube.com /browse call."""
    if "cookie" not in (raw or "").lower():
        raise AuthError("those headers contain no cookie; copy the request headers of a /browse request")
    return commit_session(lambda path: _setup_browser_json(path, raw), None, "headers", factory)
