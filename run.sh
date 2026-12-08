#!/bin/sh
set -e
cd "$(dirname "$0")"
python3 -m pytest -q tests
python3 scripts/crosscheck.py 200 200
python3 scripts/run_sample.py 100
python3 scripts/make_examples.py
