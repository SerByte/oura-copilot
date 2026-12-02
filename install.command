#!/bin/zsh
# Double-clicking in Finder runs this file in Terminal.
set -e
cd "$(dirname "$0")"
exec ./scripts/install.sh "$@"
