#!/usr/bin/env bash
# Start the sound booth app on the booth computer.
#   ./start.sh        connect to the X32 saved by setup.sh
#   ./start.sh demo   practise with a pretend X32 and room (no board needed)
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "Please run ./setup.sh first."
  exit 1
fi
. .venv/bin/activate

if [ "$1" = "demo" ]; then
  exec python -m app.main --simulate
fi
exec python -m app.main
