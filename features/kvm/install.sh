#!/usr/bin/env bash
set -euo pipefail
FEATURE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USERNAME="${_REMOTE_USER:?Dev Container remote user is required}"

groupadd -f -r kvm
usermod -aG kvm "$USERNAME"
install -D -m 0755 "$FEATURE_DIR/with-kvm.sh" /usr/local/bin/with-kvm
