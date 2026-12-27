#!/usr/bin/env bash
set -euo pipefail
FEATURE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
install -D -m 0755 "$FEATURE_DIR/with-kvm.sh" /usr/local/bin/with-kvm
install -D -m 0644 "$FEATURE_DIR/configure-kvm.py" /usr/local/lib/configure-kvm.py
