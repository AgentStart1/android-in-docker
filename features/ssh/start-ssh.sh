#!/bin/sh

if [ ! -f /usr/sbin/sshd ]; then
    echo "Error: sshd not found at /usr/sbin/sshd" >&2
    exit 1
fi

# Fedora normally generates host keys via systemd, which is absent here.
if [ -f /etc/fedora-release ]; then
    sudo -n /usr/bin/ssh-keygen -A || exit 1
fi
exec sudo -n /usr/sbin/sshd -D -e
