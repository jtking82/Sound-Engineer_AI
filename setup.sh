#!/usr/bin/env bash
# One-time setup for the booth computer (Linux Mint or Mac).
# Run it again any time to change the saved answers or after updating.
set -e
cd "$(dirname "$0")"

echo
echo "=== Sound booth setup ==="
echo

if [ "$(uname)" = "Linux" ] && command -v apt-get >/dev/null; then
  echo "Installing system packages. Your computer password may be needed."
  sudo apt-get install -y libportaudio2 python3-venv
fi

if [ ! -d .venv ]; then
  echo "Creating the Python environment..."
  python3 -m venv .venv
fi
. .venv/bin/activate
echo "Installing Python packages (this can take a minute)..."
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt

echo
echo "A few questions. Press Enter to keep what is saved, or to skip."
echo "(Everything here can also be changed later in Settings on the page.)"
echo
args=()
read -r -p "X32 IP address (on the board: Setup, then Network): " answer
[ -n "$answer" ] && args+=(--x32 "$answer")
read -r -p "PIN needed to make changes from the iPad (at least 4 characters, blank = leave as is): " answer
[ -n "$answer" ] && args+=(--pin "$answer")
read -r -p "Room microphone name, for example UMIK (blank = the computer's default): " answer
[ -n "$answer" ] && args+=(--mic "$answer")
read -r -p "X32 matrix that feeds OBS for the stream, 1 to 6 (blank = leave as is): " answer
[ -n "$answer" ] && args+=(--stream-matrix "$answer")

if [ ${#args[@]} -gt 0 ]; then
  python -m app.main --save-settings "${args[@]}" || {
    echo "That answer was not accepted. Run ./setup.sh again."; exit 1; }
fi

echo
echo "Setup complete. Start the app with:   ./start.sh"
echo "Or practise without the board with:   ./start.sh demo"
echo
