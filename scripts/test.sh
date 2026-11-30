#!/bin/bash
# Run every test for tim.ytmusic without writing caches into the plugin dir.
set -euo pipefail

ROOT=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)
cd "$ROOT"
export PYTHONDONTWRITEBYTECODE=1

# Recorded fixtures come from live responses; they must never carry session
# data. (Test code uses fake cookie names on purpose, so only fixtures are
# scanned.) `bin/ytm record` is always signed out, so none of this should
# ever appear.
echo "== secrets check (tests/fixtures)"
if grep -rIl -E '__Secure-|SAPISID|SAPISIDHASH|"cookie"|^cookie:' tests/fixtures/ 2>/dev/null \
  || grep -rIli 'authorization' tests/fixtures/ 2>/dev/null; then
  echo "secret-looking data found in the fixtures listed above" >&2
  exit 1
fi
echo "ok"

shopt -s nullglob
js_tests=(tests/*.test.js)
if (( ${#js_tests[@]} > 0 )); then
  echo "== node --test"
  node --test "${js_tests[@]}"
fi

echo "== qmltestrunner (tests/qml)"
qmltest=$(command -v qmltestrunner6 || command -v qmltestrunner || echo /usr/lib/qt6/bin/qmltestrunner)
if [[ -x "$qmltest" ]]; then
  QT_QPA_PLATFORM=offscreen "$qmltest" -input tests/qml
else
  echo "skipped: no qmltestrunner (qt6-declarative)"
fi

echo "== pytest"
uv run --quiet --no-project --with pytest --with ytmusicapi==1.12.2 --with secretstorage \
  pytest -p no:cacheprovider -q tests/backend "$@"
