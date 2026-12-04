#!/usr/bin/env bash
set -u

STOPPING=0
CHILD_PID=""

handle_term() {
  STOPPING=1
  if [ -n "${CHILD_PID}" ]; then
    kill -TERM "${CHILD_PID}" 2>/dev/null || true
    wait "${CHILD_PID}" 2>/dev/null || true
  fi
  exit 0
}

trap handle_term TERM INT

while [ "${STOPPING}" -eq 0 ]; do
  uvicorn web_ui:app --host 0.0.0.0 --port "${PORT:-8000}" &
  CHILD_PID=$!
  wait "${CHILD_PID}" || true
  CHILD_PID=""
  if [ "${STOPPING}" -eq 1 ]; then
    exit 0
  fi
  echo "[SUPERVISOR] Server exited, auto-restarting in 1s..."
  sleep 1
done
