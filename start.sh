#!/usr/bin/env bash
# Start the Sound Assistant on the booth computer.
#   ./start.sh        connect to the X32 saved by setup.sh
#   ./start.sh demo   practise with a simulated X32 and room (no board needed)
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "Please run ./setup.sh first."
  exit 1
fi
. .venv/bin/activate

X32_IP=""; PIN=""; MIC=""; STREAM_MATRIX="1"
if [ -f settings.conf ]; then . ./settings.conf; fi

if [ "$1" = "demo" ]; then
  exec python -m app.main --simulate
fi

if [ -z "$X32_IP" ]; then
  echo "No X32 address is saved yet. Please run ./setup.sh first."
  exit 1
fi

args=(--x32 "$X32_IP" --stream-matrix "$STREAM_MATRIX")
if [ -n "$MIC" ]; then args+=(--mic "$MIC"); fi
if [ -n "$PIN" ]; then args+=(--pin "$PIN"); fi
exec python -m app.main "${args[@]}"
