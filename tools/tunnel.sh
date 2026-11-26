#!/usr/bin/env bash
# Quick tunnel for the phone page: cloudflared (no account) -> https://<random>.trycloudflare.com
# Run only while checking; Ctrl+C stops it. The address changes on every start.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/tools/bin/cloudflared"
URL_FILE="$ROOT/backend/data/public_url"
PORT="${NOD_PORT:-8787}"
RELEASE="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"

if [ ! -x "$BIN" ]; then
  mkdir -p "$(dirname "$BIN")"
  echo "Downloading cloudflared (official GitHub release)..."
  curl -fL --retry 2 -o "$BIN.part" "$RELEASE"
  chmod +x "$BIN.part"
  mv "$BIN.part" "$BIN"
fi
[ -x "$BIN" ] || { echo "cloudflared is not executable: $BIN" >&2; exit 1; }

mkdir -p "$(dirname "$URL_FILE")"
rm -f "$URL_FILE"
trap 'rm -f "$URL_FILE"' EXIT

"$BIN" tunnel --url "http://localhost:$PORT" --no-autoupdate 2>&1 | while IFS= read -r line; do
  if [ ! -s "$URL_FILE" ] && [[ "$line" =~ https://[a-z0-9-]+\.trycloudflare\.com ]]; then
    url="${BASH_REMATCH[0]}"
    echo "$url" > "$URL_FILE"
    echo
    echo "Phone URL (open the link from the laptop page http://localhost:$PORT/m/link): $url/m"
    echo "Google redirect URI to add: $url/google/callback"
    echo "  Google Cloud -> Google Auth Platform -> Clients -> Helmi -> Authorized redirect URIs -> Add URI."
    echo "Backend reads the address from $URL_FILE (or set NOD_PUBLIC_URL)."
    echo
  fi
done
