#!/usr/bin/env bash
# Launch the iDevice Dashboard and open it in the browser.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

for t in idevice_id ideviceinfo; do
  command -v "$t" >/dev/null || {
    echo "Missing $t. Install with:"
    echo "  brew install libimobiledevice ideviceinstaller"
    exit 1
  }
done

PORT="${IDEVICE_DASH_PORT:-8787}"
( sleep 1; open "http://127.0.0.1:${PORT}" ) &
exec python3 server.py
