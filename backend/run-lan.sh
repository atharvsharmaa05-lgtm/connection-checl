#!/usr/bin/env bash
# Run Connection Check on your local network over HTTPS.
#
# Camera (Sync Check) and location (Find your people / People map) only work in a "secure
# context" — that means https://, or plain http on localhost. When you open the app from
# another device (a phone on the same wifi) at http://<your-ip>:8001 those features are
# blocked by the browser. Serving over https fixes that.
#
# Usage:  cd backend && ./run-lan.sh
# Then open the printed https://<ip>:8001/app URL on any device on the same network and accept
# the self-signed-certificate warning once.

set -euo pipefail
cd "$(dirname "$0")"

CERT_DIR=".certs"
KEY="$CERT_DIR/key.pem"
CRT="$CERT_DIR/cert.pem"

if [[ ! -f "$KEY" || ! -f "$CRT" ]]; then
  echo "Generating a self-signed certificate (first run only)…"
  mkdir -p "$CERT_DIR"
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -keyout "$KEY" -out "$CRT" \
    -subj "/CN=connection-check.local" >/dev/null 2>&1
fi

# Best-effort LAN IP detection (macOS en0/en1, then Linux).
IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}' || echo '')"

echo ""
echo "  Connection Check is starting on your local network (HTTPS)."
echo "  On this machine:      https://localhost:8001/app"
[[ -n "$IP" ]] && echo "  On other devices:     https://$IP:8001/app"
echo "  (Accept the certificate warning once — it's your own self-signed cert.)"
echo ""

exec uvicorn app.main:app --host 0.0.0.0 --port 8001 \
  --ssl-keyfile "$KEY" --ssl-certfile "$CRT"
