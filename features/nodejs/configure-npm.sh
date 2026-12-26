#!/usr/bin/env bash
set -euo pipefail
USERNAME="${_REMOTE_USER:?Dev Container remote user is required}"
SYSTEM_ID=$( . /etc/os-release; printf '%s' "$ID")
if [ "$USERNAME" != root ] && [ "$SYSTEM_ID" = fedora ]; then
    if ! command -v setpriv >/dev/null; then
        dnf install -y /usr/bin/setpriv && dnf clean all
    fi
elif [ "$USERNAME" != root ] && ! command -v sudo >/dev/null; then
    case "$SYSTEM_ID" in
        debian|ubuntu) apt-get update && apt-get install -y --no-install-recommends sudo && rm -rf /var/lib/apt/lists/* ;;
        alpine) apk add --no-cache sudo ;;
        arch) pacman -Sy --noconfirm --needed sudo && pacman -Scc --noconfirm ;;
        *) echo "Unsupported distribution: $SYSTEM_ID" >&2; exit 1 ;;
    esac
fi
npm config set registry "$NPM_REGISTRY" --global
if [ "$USERNAME" = root ]; then
    npm config set registry "$NPM_REGISTRY"
elif [ "$SYSTEM_ID" = fedora ]; then
    home=$(getent passwd "$USERNAME" | cut -d: -f6)
    [ -n "$home" ] || exit 1
    setpriv --reuid="$(id -u "$USERNAME")" --regid="$(id -g "$USERNAME")" --init-groups \
        env -i HOME="$home" USER="$USERNAME" LOGNAME="$USERNAME" PATH="$PATH" npm config set registry "$NPM_REGISTRY"
else
    sudo -u "$USERNAME" -H -- env PATH="$PATH" npm config set registry "$NPM_REGISTRY"
fi
