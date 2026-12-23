#!/bin/sh
# Install memorder for the current user, without sudo, and create the "memorder" command.
# Uninstall: ./install.sh --uninstall
set -eu

src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
venv="${XDG_DATA_HOME:-$HOME/.local/share}/memorder/venv"
bin="$HOME/.local/bin"
link="$bin/memorder"

# Never touch a "memorder" command this script did not create.
if [ -e "$link" ] || [ -L "$link" ]; then
    if [ "$(readlink "$link" || true)" != "$venv/bin/memorder" ]; then
        echo "Error: $link already exists and was not created by this script. Remove it and try again." >&2
        exit 1
    fi
fi

if [ "${1:-}" = "--uninstall" ]; then
    rm -f "$link"
    rm -rf "${venv:?}"
    echo "memorder has been uninstalled."
    exit 0
fi

python=${PYTHON:-python3}
if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "Error: Python 3.11 or newer is required." >&2
    exit 1
fi
if ! "$python" -c 'import venv, ensurepip' 2>/dev/null; then
    echo "Error: the venv module is incomplete." >&2
    echo "On Debian, Ubuntu or WSL: sudo apt install python3-venv" >&2
    exit 1
fi

echo "Installing memorder..."
"$python" -m venv "$venv"
"$venv/bin/python" -m pip install --quiet --upgrade "$src"
mkdir -p "$bin"
ln -sfn "$venv/bin/memorder" "$link"

echo "Done. Run: memorder [directory]"
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "First add $bin to your PATH (or open a new terminal)." ;;
esac
