#!/bin/sh
# A scheduler reads fresh evidence. No decision or mutation endpoint is invoked.
set -eu
umask 077
cd "$(dirname "$0")/.."
: "${BH_TOKEN:?Provide BH_TOKEN through a secret manager}"
PYTHON="${BH_PYTHON:-$PWD/.venv/bin/python3}"
exec "$PYTHON" app.py sync
