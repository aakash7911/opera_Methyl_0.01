#!/usr/bin/env bash
set -e
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pydantic-settings
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
