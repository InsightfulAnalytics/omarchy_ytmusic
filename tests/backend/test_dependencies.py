"""The helper runs only pinned, reviewed packages (SECURITY-RULES.md, rule 1).

The marketplace review requires immutable dependency inputs at startup: no
automatic upgrade, no build from source, no install steered by a stray uv
config. These checks read bin/ytm and the lock; they install nothing.
"""

import re
import shutil
import subprocess
import tomllib
from urllib.parse import urlparse

import pytest

from conftest import ROOT

LAUNCHER = ROOT / "bin" / "ytm"
SCRIPT = ROOT / "backend" / "ytm.py"
LOCK = ROOT / "backend" / "ytm.py.lock"


def launcher_lines():
    return [line for line in LAUNCHER.read_text().splitlines() if not line.lstrip().startswith("#")]


def by_hand_block():
    """The lines of `ytm upgrade`, the one command that leaves the lock."""
    text = "\n".join(launcher_lines())
    start = text.index("if [[ ${1-} == upgrade ]]; then")
    return text[start:text.index("\nfi\n", start)]


def script_block():
    text = SCRIPT.read_text()
    block = text[text.index("# /// script\n"):text.index("# ///\n", text.index("# /// script\n") + 1)]
    return tomllib.loads("\n".join(line[2:] for line in block.splitlines()[1:]))


def test_every_sync_and_run_installs_only_the_lock():
    calls = [line for line in launcher_lines() if re.search(r"\buv (sync|run)\b", line)]
    assert calls, "bin/ytm starts the helper through uv"
    for line in calls:
        assert "--locked" in line, f"not locked: {line.strip()}"


def test_nothing_upgrades_except_the_by_hand_command():
    text = "\n".join(launcher_lines())
    outside = text.replace(by_hand_block(), "")
    assert "--upgrade" not in outside and "uv pip" not in outside
    block = by_hand_block()
    assert "not covered" in block, "`ytm upgrade` says it leaves the reviewed versions"
    assert "--default-index https://pypi.org/simple" in block and "--only-binary :all:" in block


def test_uv_builds_nothing_reads_no_stray_config_and_downloads_no_python():
    exports = " ".join(line for line in launcher_lines() if line.startswith("export "))
    for setting in ("UV_PYTHON_DOWNLOADS=never", "UV_NO_BUILD=1", "UV_NO_CONFIG=1"):
        assert setting in exports, setting


def test_any_plugin_update_returns_to_the_lock():
    stamp = next(line for line in launcher_lines() if line.startswith("stamp()"))
    assert '"$LOCK"' in stamp and '"$MANIFEST"' in stamp


def test_the_lock_waits_a_week_and_matches_the_script():
    header = script_block()
    lock = tomllib.loads(LOCK.read_text())
    cutoff = header.get("tool", {}).get("uv", {}).get("exclude-newer")
    assert cutoff, "the script block sets exclude-newer"
    assert lock.get("options", {}).get("exclude-newer") == cutoff, "the lock was made with that cutoff"
    pinned = [dep for dep in header["dependencies"] if dep.split("[")[0].startswith(("ytmusicapi", "yt-dlp"))]
    assert pinned and all("==" in dep for dep in pinned), "ytmusicapi and yt-dlp are pinned exactly"
    if shutil.which("uv") is None:
        pytest.skip("no uv to check the lock against the script")
    check = subprocess.run(["uv", "lock", "--check", "--offline", "--script", str(SCRIPT)],
                           capture_output=True, text=True)
    assert check.returncode == 0, check.stderr


def test_every_locked_package_comes_from_pypi_with_a_hash():
    lock = tomllib.loads(LOCK.read_text())
    for package in lock["package"]:
        assert package["source"] == {"registry": "https://pypi.org/simple"}, package["name"]
        files = [package["sdist"]] if "sdist" in package else []
        files += package.get("wheels", [])
        assert files, package["name"]
        for item in files:
            assert urlparse(item["url"]).hostname == "files.pythonhosted.org", item["url"]
            assert item["hash"].startswith("sha256:"), item["url"]
