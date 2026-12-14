#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/../..:$PWD/../../src"
exec python3 simulation_launcher.py "$@"
