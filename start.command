#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/Library/Frameworks/Python.framework/Versions/3.14/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ -x .venv/bin/python ]; then exec .venv/bin/python bootstrap.py; fi
exec python3 bootstrap.py
