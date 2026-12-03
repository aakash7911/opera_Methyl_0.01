#!/usr/bin/env bash
set -euo pipefail

PORT="${1:-9222}"

if [ -d "/Applications/Opera.app" ]; then
  echo "Launching Opera with remote debugging on port ${PORT}..."
  open -na "Opera" --args --remote-debugging-port="${PORT}" "https://gemini.google.com/app"
elif [ -d "/Applications/Google Chrome.app" ]; then
  echo "Opera.app not found in /Applications. Launching Google Chrome with remote debugging on port ${PORT}..."
  open -na "Google Chrome" --args --remote-debugging-port="${PORT}" --user-data-dir="${HOME}/.gemini-browser-debug-profile" "https://gemini.google.com/app"
else
  echo "Neither Opera.app nor Google Chrome.app found in /Applications."
  exit 1
fi

echo "Browser opened. Apne Gemini Pro account me login karein, phir run karein:"
echo "  python3 main.py --mode cdp"
