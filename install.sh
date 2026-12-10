#!/usr/bin/env bash
# Manual per-user install of the sparks CLI.
# Installs the `sparks` wrapper to $PREFIX/bin and the Python library to
# $PREFIX/share/sparks, then (optionally) drops in the systemd user timer.
#
#   ./install.sh                 # install to ~/.local
#   PREFIX=/usr ./install.sh     # install system-wide (adjusts the timer path)
set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
LIB="$PREFIX/share/sparks"
BIN="$PREFIX/bin"

cd "$(dirname "$0")"

install -d "$BIN" "$LIB" "$LIB/voices"
install -m755 bin/sparks "$BIN/sparks"
install -m644 src/*.py "$LIB/"
install -m644 voices/*.md "$LIB/voices/"

# systemd user timer (optional): the service calls `$BIN/sparks catch`.
if [[ "$PREFIX" == "$HOME/.local" ]]; then
  mkdir -p "$HOME/.config/systemd/user"
  sed "s|@SPARKS@|$BIN/sparks|" systemd/luminara-sparks.service > \
    "$HOME/.config/systemd/user/luminara-sparks.service"
  install -m644 systemd/luminara-sparks.timer "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload 2>/dev/null || true
fi

echo "installed $BIN/sparks (library in $LIB)"
echo "enable auto-catch every 15 min:  sparks timer on"
