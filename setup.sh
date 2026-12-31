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

# Adds lines to .env (readable only by you) without changing what is already there.
save_env() {
  if [ -s .env ] && [ -n "$(tail -c1 .env)" ]; then echo >> .env; fi
  ( umask 177; printf '%s\n' "$@" >> .env )
  chmod 600 .env   # an existing .env keeps its old permissions otherwise
}

# Planning Center (optional). The login is typed hidden and saved only in the local .env file.
if ! grep -qs '^PCO_APP_ID=' .env; then
  echo
  read -r -p "Connect Planning Center now? (y/N): " answer
  if [ "$answer" = "y" ] || [ "$answer" = "Y" ]; then
    echo "Create a Personal Access Token at https://api.planningcenteronline.com/oauth/applications"
    read -r -s -p "Application ID (hidden): " pco_id; echo
    read -r -s -p "Secret (hidden): " pco_secret; echo
    read -r -p "Service type name (blank = Weekend Experience): " pco_type
    if [ -n "$pco_id" ] && [ -n "$pco_secret" ]; then
      save_env "PCO_APP_ID=$pco_id" "PCO_SECRET=$pco_secret" \
        "PCO_SERVICE_TYPE=${pco_type:-Weekend Experience}"
      echo "Saved to .env on this computer only. It is never uploaded."
    else
      echo "Skipped: both the ID and the Secret are needed. Run ./setup.sh again, or copy .env.example to .env."
    fi
    unset pco_id pco_secret
  fi
fi

# Session logs (optional). The key is typed hidden and saved only in the local .env file.
echo
if grep -qs '^LOGS_TOKEN=.' .env; then
  read -r -p "A logs key is saved. Enter a new one? (y/N): " answer
else
  read -r -p "Send session logs to the private logs repository? (y/N): " answer
fi
if [ "$answer" = "y" ] || [ "$answer" = "Y" ]; then
  echo "Make a key at github.com: Settings, Developer settings, Personal access tokens,"
  echo "Fine-grained tokens, Generate new token."
  echo "  Repository access: Only select repositories: jtking82/sound-assistant-logs"
  echo "  Permissions: Contents: Read and write"
  echo "  Expiration: the longest offered. These keys run out, so if uploads stop,"
  echo "  run ./setup.sh again to enter a new key."
  echo "Copy the token and paste it here."
  read -r -s -p "Token (hidden): " logs_token; echo
  if [ -n "$logs_token" ]; then
    # The last line wins, so a new key simply goes after the old one.
    save_env "LOGS_REPO=jtking82/sound-assistant-logs" "LOGS_TOKEN=$logs_token"
    echo "Saved. The log is sent each time the app closes."
  else
    echo "Skipped: nothing was pasted. Run ./setup.sh again when you have the token."
  fi
  unset logs_token
fi

echo
echo "Setup complete. Start the app with:   ./start.sh"
echo "Or practise without the board with:   ./start.sh demo"
echo
