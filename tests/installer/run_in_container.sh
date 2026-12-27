#!/bin/bash
# Run the installer's dry run (tests/installer/dry_run.sh) in a fresh Debian
# container: `make installer`. Needs Docker. No Pi, no machine, fake login only.
set -euo pipefail

image="${FINJAN_INSTALLER_IMAGE:-debian:trixie}"
repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

docker run --rm --volume "$repo_dir:/src:ro" "$image" bash /src/tests/installer/dry_run.sh
