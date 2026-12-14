#!/usr/bin/env bash
# apt-get install on a GitHub runner. The runner image carries third-party package
# sources (packages.microsoft.com, ...); when one of them fails (403, no longer
# signed), `apt-get update` exits 100 although the Ubuntu lists were refreshed. That
# is only a warning here: the install itself still has to succeed.
set -euo pipefail
if ! sudo apt-get update -q; then
  echo "::warning::apt-get update reported errors (a package source of the runner image); installing anyway"
fi
sudo apt-get install -y --no-install-recommends "$@"
