#!/usr/bin/env bash
set -euo pipefail

if [[ ! -e /dev/kvm || ( -r /dev/kvm && -w /dev/kvm ) ]]; then
    exec "$@"
fi

sudo -n /usr/bin/python3 -I /usr/local/lib/configure-kvm.py
# Apply the updated login groups before starting Supervisor and its children.
exec sudo -n -E setpriv --reuid "$(id -u)" --regid "$(id -g)" --init-groups -- \
    env HOME="$HOME" PATH="$PATH" USER="$(id -un)" LOGNAME="$(id -un)" "$@"
