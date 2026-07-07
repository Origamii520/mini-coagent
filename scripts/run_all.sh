#!/usr/bin/env bash
set -euo pipefail

python -m pytest tests -q
python scripts/bench.py
