#!/usr/bin/env bash
# Run the Fit Lab and Wardrobe browser-code tests (node --test in tools/fit-lab/web and tools/wardrobe/web) and print the result.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/../_shared/common.sh"
command -v node >/dev/null 2>&1 || { echo "[SpriteMotion] Node.js is not installed: needed for the Fit Lab web tests." >&2; exit 1; }
status=0
for folder in tools/fit-lab/web tools/wardrobe/web; do (cd "$folder" && node --test) || status=1; done
exit "$status"
