#!/usr/bin/env bash
set -euo pipefail

# Leave software emulation and already accessible devices alone.
if [[ ! -e /dev/kvm || ( -r /dev/kvm && -w /dev/kvm ) ]]; then
    exec "$@"
fi

gid=$(stat -Lc %g /dev/kvm)
if [[ "$gid" == 0 ]]; then
    echo "Cannot access /dev/kvm. Assign the device a non-root group with read/write access." >&2
    exit 1
fi

# The numeric GID may belong to an unrelated service in this image.
# Limit it to the emulator process tree. Restore sudo's environment changes
# only after setpriv has dropped back to the calling user.
groups=$(id -G)
exec sudo -n -E setpriv --reuid "$(id -u)" --regid "$(id -g)" \
    --groups "${groups// /,},$gid" -- \
    env HOME="$HOME" PATH="$PATH" USER="$(id -un)" LOGNAME="$(id -un)" "$@"
