#!/usr/bin/env bash
set -e
pip install -r requirements.txt
export SECRET_KEY="dev-secret-key-change-in-prod"
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
