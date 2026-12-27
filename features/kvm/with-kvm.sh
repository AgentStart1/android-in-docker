#!/usr/bin/env bash
set -euo pipefail

device=/dev/kvm
if [[ ! -e "$device" || ( -r "$device" && -w "$device" ) ]]; then
    exec "$@"
fi

# Docker --device creates a node on the container's private /dev tmpfs.
# Never change a bind-mounted device, a symlink or a host devtmpfs.
if [[ ! -c "$device" || -L "$device" || ! -r /sys/class/misc/kvm/dev ]] ||
   ! awk '
       $5 == "/dev" { private_dev = ($4 == "/" && $7 == "-" && $8 == "tmpfs") }
       $5 == "/dev/kvm" { mounted = 1 }
       END { exit !(private_dev && !mounted) }
   ' /proc/self/mountinfo; then
    echo "Cannot verify a private KVM node. Use Docker --device /dev/kvm." >&2
    exit 1
fi

IFS=: read -r major minor < /sys/class/misc/kvm/dev
if [[ $(stat -c '%t:%T' "$device") != $(printf '%x:%x' "$major" "$minor") ]]; then
    echo "Unexpected device at /dev/kvm" >&2
    exit 1
fi

sudo -n chgrp -h kvm "$device"
if [[ ! -r "$device" || ! -w "$device" ]]; then
    echo "The kvm group needs read/write access to /dev/kvm" >&2
    exit 1
fi
exec "$@"
