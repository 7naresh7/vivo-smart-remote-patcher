#!/usr/bin/env bash
# patch.sh - convenience wrapper. Usage:
#   ./patch.sh "/sdcard/Download/Smart Remote.apk"
set -e
cd "$(dirname "$0")"
exec python3 scripts/patch_apk.py "$@"
