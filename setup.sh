#!/usr/bin/env bash
# One-time setup for the booth computer (Linux Mint or Mac).
# Run it again any time to change the saved settings or after updating.
set -e
cd "$(dirname "$0")"

echo
echo "=== Sound Assistant setup ==="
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

X32_IP=""; PIN=""; MIC=""; STREAM_MATRIX="1"
if [ -f settings.conf ]; then . ./settings.conf; fi

echo
echo "A few questions. Press Enter to keep the value shown in [brackets]."
echo
read -r -p "X32 IP address (on the board: Setup, then Network) [$X32_IP]: " answer
X32_IP="${answer:-$X32_IP}"
read -r -p "PIN needed to make changes from the iPad (blank = no PIN) [$PIN]: " answer
PIN="${answer:-$PIN}"
read -r -p "Room microphone name, e.g. UMIK (blank = computer's default mic) [$MIC]: " answer
MIC="${answer:-$MIC}"
read -r -p "X32 matrix that feeds OBS for the stream [$STREAM_MATRIX]: " answer
STREAM_MATRIX="${answer:-$STREAM_MATRIX}"

{
  echo "# Saved by setup.sh. Run ./setup.sh again to change these."
  printf 'X32_IP=%q\n' "$X32_IP"
  printf 'PIN=%q\n' "$PIN"
  printf 'MIC=%q\n' "$MIC"
  printf 'STREAM_MATRIX=%q\n' "$STREAM_MATRIX"
} > settings.conf

echo
echo "Setup complete. Start the assistant with:  ./start.sh"
echo "Or practise without the board with:       ./start.sh demo"
echo
