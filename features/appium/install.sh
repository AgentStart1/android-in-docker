#!/usr/bin/env bash
set -euo pipefail
REMOTE_USER="${_REMOTE_USER:?Dev Container remote user is required}"
REMOTE_HOME="${_REMOTE_USER_HOME:-$(getent passwd "$REMOTE_USER" | cut -d: -f6)}"
[ -n "$REMOTE_HOME" ] || { echo 'Remote user home is missing' >&2; exit 1; }
command -v node >/dev/null && command -v npm >/dev/null || {
    echo 'Select a Node.js Feature before Appium.' >&2
    exit 1
}
system=$( . /etc/os-release; printf '%s' "$ID")
if [ "$REMOTE_USER" != root ] && [ "$system" = fedora ]; then
    if ! command -v setpriv >/dev/null; then
        dnf install -y /usr/bin/setpriv && dnf clean all
    fi
elif [ "$REMOTE_USER" != root ] && ! command -v sudo >/dev/null; then
    case "$system" in
        debian|ubuntu) apt-get update && apt-get install -y --no-install-recommends sudo && rm -rf /var/lib/apt/lists/* ;;
        alpine) apk add --no-cache sudo ;;
        arch) pacman -Sy --noconfirm --needed sudo && pacman -Scc --noconfirm ;;
        *) echo "Unsupported distribution: $system" >&2; exit 1 ;;
    esac
fi
# Expose Node and Appium to services and sudo without requiring shell initialization.
node_binary=$(command -v node)
[ "$node_binary" = /usr/local/bin/node ] || ln -sfn "$node_binary" /usr/local/bin/node
npm install -g "appium@${VERSION:-3.9.1}"
appium_binary="$(npm prefix -g)/bin/appium"
[ -x "$appium_binary" ] || { echo 'Appium executable not found' >&2; exit 1; }
[ "$appium_binary" = /usr/local/bin/appium ] || ln -sfn "$appium_binary" /usr/local/bin/appium
run_appium() {
    local environment=(HOME="$REMOTE_HOME" PATH="$PATH")
    if [ -n "${NODE_EXTRA_CA_CERTS:-}" ]; then
        environment+=(NODE_EXTRA_CA_CERTS="$NODE_EXTRA_CA_CERTS")
    fi
    if [ "$REMOTE_USER" = root ]; then
        env "${environment[@]}" "$appium_binary" "$@"
    elif [ "$system" = fedora ]; then
        # Image builds have no PAM login session. Drop privileges for user-owned extensions.
        setpriv --reuid="$(id -u "$REMOTE_USER")" --regid="$(id -g "$REMOTE_USER")" --init-groups \
            env -i USER="$REMOTE_USER" LOGNAME="$REMOTE_USER" "${environment[@]}" "$appium_binary" "$@"
    else
        sudo -u "$REMOTE_USER" -H -- env "${environment[@]}" "$appium_binary" "$@"
    fi
}
# UiAutomator2 9 requires Appium 4; keep the driver compatible with Appium 3.
run_appium driver install uiautomator2@8.7.3
run_appium plugin install storage@2.0.2
run_appium plugin install inspector@2026.9.2
