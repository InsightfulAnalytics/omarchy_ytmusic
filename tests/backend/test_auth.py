import json
import stat
from types import SimpleNamespace

import pytest

import ytm_auth as auth


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


class FakeClient:
    accept = True

    def __init__(self, path=None):
        self.path = path

    def get_account_info(self):
        if not self.accept:
            raise RuntimeError("HTTP 401")
        return {"accountName": "Test User", "channelHandle": "@test", "accountPhotoUrl": "https://x/p.jpg"}


class RejectingClient(FakeClient):
    accept = False


class VisitorClient(FakeClient):
    headers = {"X-Goog-Visitor-Id": "VISITOR"}


def fake_setup(monkeypatch):
    def setup(path, raw):
        cookie = next(line.split(":", 1)[1].strip() for line in raw.splitlines() if line.lower().startswith("cookie:"))
        path.write_text(json.dumps({"cookie": cookie, "x-goog-authuser": "0"}))

    monkeypatch.setattr(auth, "_setup_browser_json", setup)


def test_cookies_txt_is_netscape_format():
    text = auth.cookies_txt([
        auth.cookie_record(".youtube.com", "A", "1", expires=1900000000),
        auth.cookie_record("music.youtube.com", "B", "2", secure=False),
    ])
    lines = text.splitlines()
    assert lines[0] == "# Netscape HTTP Cookie File"
    assert lines[1].split("\t") == [".youtube.com", "TRUE", "/", "TRUE", "1900000000", "A", "1"]
    assert lines[2].split("\t") == ["music.youtube.com", "FALSE", "/", "FALSE", "0", "B", "2"]


def test_cookies_from_header_and_headers_raw():
    records = auth.cookies_from_header("SID=abc; __Secure-3PAPISID=def; broken; X=")
    assert [(r["name"], r["value"]) for r in records] == [("SID", "abc"), ("__Secure-3PAPISID", "def"), ("X", "")]
    raw = auth.headers_raw("SID=abc", authuser=1)
    assert "cookie: SID=abc" in raw and "x-goog-authuser: 1" in raw and "SAPISIDHASH" in raw


def test_load_client_states(config_dir):
    client, state = auth.load_client(factory=FakeClient)
    assert state == "none" and client.path is None

    def broken(path=None):
        if path:
            raise ValueError("bad file")
        return FakeClient()

    config_dir.mkdir(parents=True)
    (config_dir / "browser.json").write_text("{}")
    assert auth.load_client(factory=broken)[1] == "invalid"
    assert auth.load_client(factory=FakeClient)[1] == "ok"


def test_load_client_remembers_visitor_id(config_dir):
    config_dir.mkdir(parents=True)
    path = config_dir / "browser.json"
    path.write_text(json.dumps({"cookie": "SID=a"}))
    assert auth.load_client(factory=VisitorClient)[1] == "ok"
    assert json.loads(path.read_text())["x-goog-visitor-id"] == "VISITOR"
    assert mode(path) == 0o600
    before = path.read_text()
    auth.load_client(factory=VisitorClient)
    assert path.read_text() == before


def test_a_visitor_id_goes_only_into_the_session_it_came_with(config_dir):
    """A sign-in that replaced browser.json after the client was made keeps its file."""
    config_dir.mkdir(parents=True)
    path = config_dir / "browser.json"
    path.write_text(json.dumps({"cookie": "SID=new"}))

    class Old:
        headers = {"X-Goog-Visitor-Id": "OLD-VISITOR"}
        _auth_headers = {"cookie": "SID=old"}

    auth.remember_visitor_id(path, Old())
    assert json.loads(path.read_text()) == {"cookie": "SID=new"}
    Old._auth_headers = {"cookie": "SID=new"}
    auth.remember_visitor_id(path, Old())
    assert json.loads(path.read_text())["x-goog-visitor-id"] == "OLD-VISITOR"


def test_session_lock_is_reentrant_in_a_thread_and_shared_across_processes(config_dir):
    import subprocess
    import sys

    with auth.session_lock():
        with auth.session_lock():  # a prune inside Worker.load's lock
            pass
        probe = subprocess.run(
            [sys.executable, "-c",
             "import fcntl, os, sys; fd = os.open(sys.argv[1], os.O_RDWR)\n"
             "try:\n    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); print('free')\n"
             "except BlockingIOError:\n    print('held')",
             str(config_dir / ".session.lock")], capture_output=True, text=True, check=True)
        assert probe.stdout.strip() == "held", "still held after the inner block"
    assert not (config_dir / ".session.lock").is_symlink()


def test_sign_in_saves_visitor_id(config_dir, monkeypatch):
    fake_setup(monkeypatch)
    auth.import_from_headers("cookie: SID=a; __Secure-3PAPISID=b\n", factory=VisitorClient)
    assert json.loads((config_dir / "browser.json").read_text())["x-goog-visitor-id"] == "VISITOR"


def test_paste_sign_in_writes_private_files(config_dir, monkeypatch):
    fake_setup(monkeypatch)
    account = auth.import_from_headers("accept: */*\ncookie: SID=abc; __Secure-3PAPISID=def\n", factory=FakeClient)
    assert account["name"] == "Test User" and account["method"] == "headers"
    assert mode(config_dir) == 0o700
    for name in auth.SESSION_FILES:
        assert mode(config_dir / name) == 0o600
    assert "__Secure-3PAPISID\tdef" in (config_dir / "cookies.txt").read_text()
    assert json.loads((config_dir / "account.json").read_text())["handle"] == "@test"
    assert auth.whoami()["name"] == "Test User"
    assert not [p for p in config_dir.iterdir() if p.name.startswith(".new-")]


def test_rejected_session_keeps_the_old_one(config_dir, monkeypatch):
    fake_setup(monkeypatch)
    auth.import_from_headers("cookie: SID=old; __Secure-3PAPISID=old\n", factory=FakeClient)
    with pytest.raises(auth.AuthError):
        auth.import_from_headers("cookie: SID=new; __Secure-3PAPISID=new\n", factory=RejectingClient)
    assert "SID=old" in (config_dir / "browser.json").read_text()
    assert not [p for p in config_dir.iterdir() if p.name.startswith(".new-")]


def test_headers_without_cookie_are_refused(config_dir):
    with pytest.raises(auth.AuthError):
        auth.import_from_headers("accept: */*\n")


def test_browser_import(config_dir, monkeypatch, tmp_path):
    fake_setup(monkeypatch)
    profile = tmp_path / "Default"
    profile.mkdir()

    def cookie(domain, name, value):
        return SimpleNamespace(domain=domain, name=name, value=value, path="/", secure=True, expires=1900000000)

    jar = [cookie(".youtube.com", "SID", "abc"), cookie(".youtube.com", "__Secure-3PAPISID", "def"),
           cookie(".google.com", "NID", "g"), cookie(".example.com", "X", "ignored")]
    seen = {}

    def extractor(browser, profile, logger, keyring):
        seen.update(browser=browser, profile=profile, keyring=keyring)
        return jar

    account = auth.import_from_browser("chromium", str(profile), factory=FakeClient, extractor=extractor)
    assert seen == {"browser": "chromium", "profile": str(profile), "keyring": "GNOMEKEYRING"}
    assert account["method"] == "browser:chromium"
    browser_json = json.loads((config_dir / "browser.json").read_text())
    assert browser_json["cookie"] == "SID=abc; __Secure-3PAPISID=def"
    cookies = (config_dir / "cookies.txt").read_text()
    assert ".youtube.com\tTRUE" in cookies, cookies
    assert "google.com" not in cookies and "example.com" not in cookies, "YouTube's cookies only"


def test_an_old_cookie_file_loses_its_google_cookies(config_dir):
    path = config_dir / "cookies.txt"
    config_dir.mkdir(parents=True, exist_ok=True)
    path.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\ta\n"
                    ".google.com\tTRUE\t/\tTRUE\t0\tSID\tg\naccounts.google.com\tFALSE\t/\tTRUE\t0\tLSID\tl\n"
                    "music.youtube.com\tFALSE\t/\tTRUE\t0\tX\tm\n.notyoutube.com\tTRUE\t/\tTRUE\t0\tY\tn\n")
    assert auth.prune_cookie_file() is True
    text = path.read_text()
    assert "google.com" not in text and "notyoutube" not in text
    assert "\tSID\ta" in text and "\tX\tm" in text and oct(path.stat().st_mode & 0o777) == "0o600"
    assert auth.prune_cookie_file() is False, "nothing left to drop"


def test_browser_import_needs_signed_in_profile(config_dir, tmp_path):
    def extractor(browser, profile, logger, keyring):
        return [SimpleNamespace(domain=".youtube.com", name="PREF", value="x", path="/", secure=True, expires=0)]

    with pytest.raises(auth.AuthError, match="not signed in"):
        auth.import_from_browser("chromium", str(tmp_path), factory=FakeClient, extractor=extractor)


def test_keyring_view_skips_hidden_items_and_other_apps_keys(monkeypatch):
    collection = pytest.importorskip("secretstorage.collection")
    exceptions = pytest.importorskip("secretstorage.exceptions")
    item = pytest.importorskip("secretstorage.item")
    keys = {
        "/k/portal": None,  # Secret portal app key: listed, but gnome-keyring refuses the read
        "/k/code": ("Chromium Safe Storage", "Code"),  # VS Code's Electron key, same label
        "/k/chromium": ("Chromium Safe Storage", "chromium"),
        "/k/claude": ("Claude Safe Storage", "Claude"),
    }

    class FakeItem:
        def __init__(self, connection, path, session=None):
            if keys[path] is None:
                raise exceptions.ItemNotFoundException("Item does not exist!")
            self.path = path

        def get_label(self):
            return keys[self.path][0]

        def get_attributes(self):
            return {"application": keys[self.path][1]}

    monkeypatch.setattr(item, "Item", FakeItem)
    keyring = collection.Collection.__new__(collection.Collection)
    keyring.connection = keyring.session = None
    keyring._collection = SimpleNamespace(get_property=lambda name: list(keys))
    original = collection.Collection.get_all_items

    with auth.browser_keyring_view("chromium"):
        assert [i.path for i in keyring.get_all_items()] == ["/k/chromium", "/k/claude"]
    with auth.browser_keyring_view("brave"):  # no key of its own: nothing is filtered by owner
        assert [i.path for i in keyring.get_all_items()] == ["/k/code", "/k/chromium", "/k/claude"]
    assert collection.Collection.get_all_items is original

def test_logout_removes_session(config_dir, monkeypatch):
    fake_setup(monkeypatch)
    auth.import_from_headers("cookie: SID=a; __Secure-3PAPISID=b\n", factory=FakeClient)
    assert sorted(auth.logout()) == sorted(auth.SESSION_FILES)
    assert auth.whoami() is None
    assert auth.logout() == []


def test_anonymous_client_has_no_auth_and_english(monkeypatch, config_dir):
    from ytmusicapi.auth.types import AuthType

    monkeypatch.setattr(auth, "_anonymous", None)
    config_dir.mkdir(parents=True)
    (config_dir / "browser.json").write_text("{}")  # a saved session must not matter
    client = auth.anonymous_client()
    assert client.auth_type == AuthType.UNAUTHORIZED
    assert client.language == "en" and client.context["context"]["client"]["hl"] == "en"
    assert "onBehalfOfUser" not in client.context["context"]["user"]
    assert auth.anonymous_client() is client, "built once, then reused"


def test_anonymous_client_uses_the_factory_once(monkeypatch):
    made = []

    def make(**kwargs):
        made.append(kwargs)
        return SimpleNamespace(**kwargs)

    monkeypatch.setattr(auth, "_anonymous", None)
    first = auth.anonymous_client(factory=make)
    assert auth.anonymous_client(factory=make) is first
    assert made == [{"language": "en"}]


# ---- identity and client settings ---------------------------------------------------


class KwargsClient(FakeClient):
    def __init__(self, path=None, **kwargs):
        super().__init__(path)
        self.kwargs = kwargs
        self._auth_headers = {"x-goog-authuser": "0"} if path else {}


def test_load_client_passes_identity_and_location(config_dir):
    config_dir.mkdir(parents=True)
    (config_dir / "browser.json").write_text(json.dumps({"cookie": "SID=a", "x-goog-authuser": "0"}))
    client, state = auth.load_client(factory=KwargsClient)
    assert state == "ok" and client.kwargs == {}, "no identity, no settings: YTMusic(path) as before"
    client, _ = auth.load_client(factory=KwargsClient, settings={"location": "AU"},
                                 identity={"pageId": "1234", "authUser": None})
    assert client.kwargs == {"user": "1234", "location": "AU"} and client._auth_headers["x-goog-authuser"] == "0"
    client, _ = auth.load_client(factory=KwargsClient, identity={"pageId": None, "authUser": 2})
    assert client.kwargs == {} and client._auth_headers["x-goog-authuser"] == "2"
    assert json.loads((config_dir / "browser.json").read_text())["x-goog-authuser"] == "0", "set in memory only"
    assert auth.load_client(factory=KwargsClient, settings={"location": "ZZ"})[0].kwargs == {}


def test_load_client_signed_out_ignores_the_identity(config_dir):
    client, state = auth.load_client(factory=KwargsClient, settings={"location": "DE"},
                                     identity={"pageId": "1234", "authUser": 1})
    assert state == "none" and client.kwargs == {"location": "DE"} and client.path is None


def test_identity_file_is_private_ids_only(config_dir):
    assert auth.read_identity() is None
    auth.save_identity(auth.checked_identity("1234", 1))
    path = config_dir / "identity.json"
    assert mode(path) == 0o600 and mode(config_dir) == 0o700
    assert json.loads(path.read_text()) == {"version": 1, "pageId": "1234", "authUser": 1}
    assert auth.read_identity() == {"pageId": "1234", "authUser": 1}
    auth.save_identity(None)
    assert not path.exists() and auth.read_identity() is None
    assert auth.checked_identity(None, None) is None
    for page_id, auth_user in (("12a", None), (5, None), (None, 10), (None, -1), (None, True), (None, 1.0)):
        with pytest.raises(ValueError):
            auth.checked_identity(page_id, auth_user)


def test_saved_auth_user_reads_the_session_index(config_dir):
    assert auth.saved_auth_user() == 0
    config_dir.mkdir(parents=True)
    (config_dir / "browser.json").write_text(json.dumps({"X-Goog-AuthUser": "2"}))
    assert auth.saved_auth_user() == 2
    (config_dir / "browser.json").write_text("{broken")
    assert auth.saved_auth_user() == 0
    assert auth.session_auth_user(KwargsClient("p")) == 0 and auth.session_auth_user(object()) == 0


def _signed_in_from_browser(config_dir, cookie, method="browser:chromium"):
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "browser.json").write_text(json.dumps({"cookie": cookie, "x-goog-authuser": "1",
                                                         "x-goog-visitor-id": "V"}))
    (config_dir / "account.json").write_text(json.dumps({"name": "N", "method": method}))
    (config_dir / "identity.json").write_text(json.dumps({"pageId": "123"}))


def _browser_jar(*pairs):
    def extractor(browser, profile, logger, keyring):
        return [SimpleNamespace(domain=".youtube.com", name=n, value=v, path="/", secure=True, expires=0)
                for n, v in pairs]

    return extractor


def test_renew_copies_the_browsers_rotated_cookies(config_dir, monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "CHROMIUM_PROFILES", (tmp_path,))
    (tmp_path / "Cookies").write_text("")
    _signed_in_from_browser(config_dir, "__Secure-3PAPISID=same; __Secure-1PSIDTS=old")
    fresh = _browser_jar(("__Secure-3PAPISID", "same"), ("__Secure-1PSIDTS", "new"))
    assert auth.renew_from_browser(extractor=fresh) is True
    saved = json.loads((config_dir / "browser.json").read_text())
    assert saved["cookie"] == "__Secure-3PAPISID=same; __Secure-1PSIDTS=new"
    assert saved["x-goog-authuser"] == "1" and saved["x-goog-visitor-id"] == "V"
    assert "\t__Secure-1PSIDTS\tnew" in (config_dir / "cookies.txt").read_text()
    assert (config_dir / "identity.json").exists(), "the same sign-in keeps its identity"


def test_renew_never_switches_to_another_sign_in(config_dir, monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "CHROMIUM_PROFILES", (tmp_path,))
    (tmp_path / "Cookies").write_text("")
    _signed_in_from_browser(config_dir, "__Secure-3PAPISID=mine; __Secure-1PSIDTS=old")
    other = _browser_jar(("__Secure-3PAPISID", "theirs"), ("__Secure-1PSIDTS", "new"))
    assert auth.renew_from_browser(extractor=other) is False
    assert "mine" in json.loads((config_dir / "browser.json").read_text())["cookie"]


def test_renew_needs_a_browser_sign_in(config_dir):
    _signed_in_from_browser(config_dir, "__Secure-3PAPISID=same", method="headers")

    def extractor(*args, **kwargs):
        raise AssertionError("a pasted session is never read from a browser")

    assert auth.renew_from_browser(extractor=extractor) is False


def test_renew_without_a_signed_in_browser(config_dir, monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "CHROMIUM_PROFILES", (tmp_path,))
    (tmp_path / "Cookies").write_text("")
    _signed_in_from_browser(config_dir, "__Secure-3PAPISID=same")
    assert auth.renew_from_browser(extractor=_browser_jar(("PREF", "x"))) is False
