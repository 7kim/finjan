#!/bin/bash
# Run the installer's dry run (tests/installer/dry_run.sh) in a fresh Debian
# container: `make installer`. Needs Docker. No Pi, no machine, fake login only.
#
# NET_ADMIN lets the dry run load the hub's firewall (#29). It applies only to
# the container's own network namespace, so the host's rules are untouched.
set -euo pipefail

image="${FINJAN_INSTALLER_IMAGE:-debian:trixie}"
repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

docker run --rm --cap-add NET_ADMIN --volume "$repo_dir:/src:ro" "$image" \
    bash /src/tests/installer/dry_run.sh
