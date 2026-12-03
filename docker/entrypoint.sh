#!/usr/bin/env bash
set -euo pipefail

export PORT="${PORT:-8000}"
export DISPLAY=":99"

rm -f /tmp/.X99-lock /tmp/.X11-unix/X99

Xvfb :99 -screen 0 1360x900x24 -ac +extension GLX +render -noreset &
sleep 1

fluxbox >/tmp/fluxbox.log 2>&1 &

if [ -n "${VNC_PASSWORD:-}" ]; then
  x11vnc -display :99 -forever -shared -passwd "${VNC_PASSWORD}" -rfbport 5900 >/tmp/x11vnc.log 2>&1 &
else
  x11vnc -display :99 -forever -shared -nopw -rfbport 5900 >/tmp/x11vnc.log 2>&1 &
fi

websockify --web=/usr/share/novnc 6080 127.0.0.1:5900 >/tmp/websockify.log 2>&1 &

uvicorn web_ui:app --host 127.0.0.1 --port 8001 &

rm -f /etc/nginx/sites-enabled/default /etc/nginx/conf.d/default.conf
envsubst '${PORT}' < /app/docker/nginx.conf.template > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
