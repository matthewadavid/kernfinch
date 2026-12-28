#!/bin/sh
# Install Kernfinch for this user, without administrator rights:
#   curl -LsSf https://raw.githubusercontent.com/matthewadavid/kernfinch/main/install.sh | sh
# It uses uv (https://docs.astral.sh/uv), which also brings a Python of its own, and installs uv
# first if this computer has none. Remove Kernfinch again with: uv tool uninstall kernfinch
set -eu
source=${KERNFINCH_SOURCE:-https://github.com/matthewadavid/kernfinch/archive/refs/heads/main.zip}

before=$PATH
PATH="$HOME/.local/bin:$PATH"
export PATH
if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv first, from https://astral.sh/uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi

uv tool install --force --python 3.13 "kernfinch @ $source"
# uv looks at PATH to decide whether new terminals need the folder, so show it the PATH from before.
uv=$(command -v uv)
PATH="$before" "$uv" tool update-shell >/dev/null 2>&1 || true

echo
kernfinch
echo
echo "If the command kernfinch is not found, open a new terminal window."
