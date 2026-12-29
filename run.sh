#!/bin/sh
# Sets FTC Blocks up on the first run, then starts it.
set -e
here=$(cd "$(dirname "$0")" && pwd)
py="$here/.venv/bin/python"
[ -x "$py" ] || python3 -m venv "$here/.venv"
"$py" -c "import sys, importlib.util as u; sys.exit(not all(map(u.find_spec, ('tree_sitter', 'tree_sitter_java', 'webview', 'anthropic'))))" 2>/dev/null || "$py" -m pip install -e "$here"
exec "$py" -m ftcblocks "$@"
