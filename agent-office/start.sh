#!/bin/sh
# Sets up on first run, then opens the office.
set -e
cd "$(dirname "$0")"
[ -d node_modules/ffmpeg-static ] || npm install --no-audit --no-fund
exec node server.js
