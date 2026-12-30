#!/bin/sh
# Sets up on first run, then opens the office.
set -e
cd "$(dirname "$0")"
[ -d node_modules ] || npm install --no-audit --no-fund
python3 -c "import PIL" 2>/dev/null || python3 -m pip install -r requirements.txt
exec node server.js
